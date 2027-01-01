# Changes

## 0.22.1 — 2027-01-01

**A label with a sign is what was typed: D-1 was read as D+1.** Same tables (v24), same settings: install the wheel on every host, `superset supagent init` once, restart. From 0.22.0 there is nothing to learn again.

* **D-1 stays D-1.** Where a field holds D+1 and D-1, the step that writes the names of a question as the data write them (*new york*: NEW_YORK) took one for the other, since both are "D1" without their sign. The question was changed before the LLM read it, so the answer was 0, or the figure of another day, with the wrong label in its text. Names are still found whatever stands between their words: a space, a dash, an underscore. Another sign makes another name, and when two names are as near, none is taken.
* **The label that you type is the one that is asked, whatever the LLM writes**: *DAY_LABEL D-1*, *DAY_LABEL value (D-1)*, *valeur D-1*, and *the D-1 errors*, without the name of the field. When the learning has not seen it yet, it is asked all the same, in the field that holds the others: it was left out without a word, or the LLM was told to take one of the known labels.
* **Two labels are two**: *DAY_LABEL D-1 or D-2* counted D-1 only, under a title that said both. What follows a comma is taken with it only when it is a label too, or a value of the same field.
* **The title follows the label**: after an answer on D-1, *and for D-2?* counted D-2 under a title that still said D-1. The same for any condition that the next question replaces.
* *D–1* with the long dash of a phone or of a text processor, and *D - 1* when the data have this value, are D-1.
* *Erreurs de cette semaine*: "cette" was read as the name of an index, and the week was lost.

Measured (the lab, 2027-01-01): 5,974 unit tests passed, none failed, 97.0 % of the lines and 92.0 % of the branches, 260 of them new and about these labels; 30 more for the MCP server, 24 in a browser. 260 earlier questions, answered again with the recorded answers of the LLM: 259 the same as 0.22.0, no error; the other one gives the same answer with both versions when it is asked again. With the real LLM, on an index that holds D-1, D-2 and D-3 where D+1 was learned too: the question of the report and its labels one by one, with the counts that OpenSearch gives directly.

## 0.22.0 — 2027-01-01

**The learning says what each field holds and by which date each index is read; the chat uses it, reads the index that you name, and explains an empty answer.** Same tables (v24), same settings: install the wheel on every host, `superset supagent init` once, restart, then *Learn now* once. 0.21.0 was not published on its own: its changes, below, are in this version.

**The fields of an index**

* **What a field is comes from its type and its values**, not from its name alone: a state (*how it ended or is going: OK, KO, RUNNING*), a cause (*what went wrong: MEMORY, NETWORK*), how serious it is (*SEVERITY*, *PRIORITY*), a category, a code written as a number, a measure with its unit and its range, a free text, a label of days, an identifier, the time of the records, a date to come. With
  how many records have it, when they are few. It is written in the *Data dictionary*, in the answers to programs (`describe`), and it is what the LLM reads: not a list of names.
* **A text without keyword is learned too**: it was not known at all. A few short values that come again are a category; else it is a text to show. No text of a record is kept.
* **The values of the last days are learned**, not only those of the first records of each index: a state that no record of that sample had was "no value of this field".
* **Indices that are on no dashboard are learned in turn**, 60 of them at least each time. With many indices on the dashboards, no other one was ever read in detail.

**The date of an index**

* `@timestamp`, `@timestamp_date`, a trade time, a creation date: the learning takes what the catalog says, then the date that the charts of your team use for this index, then the one of its dataset, then the date that nearly every record has, that is not to come and that has hours. The page of the index says which one and why. A chart and a figure of the chat are read by the same date.
* The page of an index in the *Data dictionary* says which one is used and why: *Dated by @timestamp_date (said in the catalog)*. The answer says it in *Source*, when it is not the plain timestamp: *today (00:00 to 15:00), dated by created_on*.
* **The word of the question says which date**: *notices closed this week* counts by the date when they were closed, *opened yesterday* by the one when they were opened, when the index has such a date. It was "not limited to closed", or a line for each second of that date.
* **When the data stop before now**, *last 24 hours* are the 24 hours before the last record, as before; *Source* now gives these dates too.

**What the question points at**

* **An index that is named is the only one read**: *only on the job_events index*, *in the job-events\* index*, *dans l'index job_events*, with any sign between its words. Its name is no longer looked for among the values of the data. Two indices whose names differ by a sign: the one that is typed; when it has ended, the answer offers the other one, by one click.
* Between two copies of an index, the one that has records in the period is read.
* **A chart can be the example**: *like the chart Status Distribution*, or *see this chart: ...* after an empty answer. Its index, its conditions and its split are used for your question, and the answer says it first.
* **What is inside an index**: *what's in the deals index?*, *which fields does job_events have?*, *que contient l'index deals ?* give its records, its date, what each field holds, and questions to ask. It was the list of all the exporters. *What values can status_info take?* gives those of that field, and of no other.
* **Indices that have fields with the same names.** A value (a server, an application, a state) was known of the first index that has it in a field of this name, and of no other: with EXEC_HOST or APPLICATION in several indices, the chat went to the wrong one. It is now known of each index, up to 12 for one database.
* **A server, in an index with a host for each step of each job**: *cpu of srv-lon-00\**, *runs of srv-1, srv-2* look at the field that nearly every record has, and all the servers of a question are one kind of thing. The CPU of every server was given, or only the first two servers were kept.
* **An index that many applications write** has fields with the name of each one (`ORCHID_STEPS.load.duration`, `TULIPS_STEPS.load.duration`, by hundreds). Asked of ORCHID, those of the others are left out of what the LLM reads and of what the chat asks back. *Average duration of ORCHID by step* gives one figure for each step, up to 12, when each step has a field of its own.
* A value that several fields hold is of the field that the records have: an application was looked for in a field that one record in three hundred has, beside APPLICATION.

* **A field can be asked by itself**: *where is STATUS_INFO?* gives the indices that have it and what it holds in each; *what statuses exist?*, *the deals index, which desks are there?* give the values.
* **Names of several words** (*night batch*, *back office*) are looked up whole. **A name with a slip** is read as the nearest known one, and the answer says so: *Read as: orchd = ORCHID*. **A name that nobody here has** is said (*Not limited to "zephyr"*); the figures of all the others were given without a word.

**What went wrong**

* *Errors* are the records whose state says it (KO, FAILED); without such a state, those whose cause has a value. *Errors by category* counted every record, first those with an empty category.
* A failure is one under another word: *failed runs* reads the index of the runs, FAILED there, also when another index says KO.
* *Failures per queue* reads the index that has both, also when metrics of queues have a nearer name. *X failed today, why?* looks at the failures of X; it looked at all its records.
* *Show me the descriptions*: the texts are listed, one line for each record; when few records have one, only those (the last ten lines were often ten empty ones).
* *What kinds of failures?* are split by their cause, not by their state. *In the red*, *en rouge* mean failed.
* A question can be split by a code (*by exit code*, *by priority*) and by a text without keyword when it has at most 20,000 records in the period; above that, the answer says why it is not read and what to ask.

**When nothing is found**

* If nobody typed the condition, the chat looks at what the field holds now: another word for a failure is read in its place and the answer says so; else the values that are there are given with their counts; or it says that there is no record at all. It was a bare "No data", also for a split.
* **A comparison that is too slow no longer loses the figure**: after 12 seconds more, the figure of the period is given, with *not compared with the usual*. It was "its server did not answer in time".
* *The last hour*, asked again later in the same chat, ends now, not at the time of the first question.
* **"Nothing unusual" is no longer said of a server whose figures are in a database that you may not query**: the missing right is said first, with the name of the database.
* **A correction keeps the figure**: *no, only SHOP*, *no, by host*, *non, par serveur*. "No" was read as what is asked.
* *By team and severity*: one split at a time, and the answer says how to ask for the other one; it was lost without a word. *Ever* and *of all time* read the last 92 days, the most that is read, and the answer says it; it was the last 24 hours.
* "Without X, which could not be applied" is no longer said when X was applied, and its reason is in plain words, in the language of the question.

**The answer is what is asked**

* *How many jobs had errors?* gives the number; a line for each job came, without the total. *Notices by severity, how many critical?* gives every severity; only the critical ones were left.
* When the chat adds a split that nobody typed, the title of the table says the total: *Failed jobs by application, last 24 hours (**36** in all)*.
* *Memory used by the jobs* is the field of the jobs that says it, in GiB; it was the memory of the servers. A unit is read behind a type ending (`MEMORY_USED_BYTES_l`).
* *No, by host*, when nothing was asked before: the chat asks what to show, with three examples to click. It took one metric among thousands.

**What the last exam showed, corrected after it**

* **The period that is written is the one that was read.** When the last record of an index is 57 minutes old, the 24 hours before that record are counted: *Source* says it now, always; under an hour it was not said.
* *Exit codes list* gives the numbers of a code (`EXIT_CODE`: 0, 1, 2, 137). *What values can STATUS_INFO take?* says them for every index that has the field, one line for those that hold the same; only four indices were shown.
* *Any errors of X?*, then *what about the business-day label D-1?*: the errors of X with this label. It was every record of D-1, of all the applications.
* *Notices opened or closed this week* is two figures, each by its own date, of one index. *Average duration and biggest memory user*: the average of all, and the users by memory; the average was split by user.
* An index that is named and was not read is said: *same for the deals* gave the batch again, without a word about the deals. An index that exists is never said to be missing.
* **A split that the source does not have is said, before the figures**, when its figures are given: *deals by host*, and the deals have no host: *By host: … has no field for it, so it is split by desk*, or the total and what it can be split by. It was split by something else without a word. When a field may be the one that you mean, this is not said. Some questions of this kind still get no figure: *nothing says it*.
* *Notices closed this week* reads the index of that name by its closing date, not another index that has a state CLOSED.
* A dashboard panel whose data have a day and no hour is kept for ten minutes for all the processes of Superset; each one read it again.

Measured (the lab, 2027-01-01): 5,714 unit tests passed, none failed, 97.0 % of the lines and 92.0 % of the branches; 30 more for the MCP server, 24 in a browser. Two exams of 36 questions that nobody here had read, asked once to each version on practice indices (the jobs index has 315 fields): right 7 with 0.20.1, 9 with 0.21.0 and 17 with 0.22.0 in the first; 9, 11 and 23 in the second, where 0.22.0 was wrong without a word 6 times (11 with 0.20.1, 9 with 0.21.0). The corrections made after the second exam were tested one by one, not by a new exam. 260 earlier questions, read again with the same answers of the LLM: 228 the same as 0.21.0, no error; the 32 others were read one by one: other words, a date or a total that is now said, and 5 follow-ups without a recorded answer of the LLM, which could not be compared.

## 0.21.0 — 2026-12-29

**A server is found however its name is written, a question that can mean several things is asked back, and an answer holds only what was asked.** Same tables (v24), same settings: install the wheel on every host, `superset supagent init` once, restart.

**The name of a server**

* **One rule everywhere**: *srv-3*, *SRV-3*, *srv-3:9100* and *srv-3.example.com* are one server: in the chat, in the metrics, in the indices, in the panels of the dashboards, in the map and for programs. When two sources write it in two ways, one line has both figures.
* **A regular expression**: *cpu of srv-(lon|par)-00[1-3]*, *srv-lon-\d+*, *srv-1|srv-2*, *instance=~"srv-lon-.\*"*, with or without the domain, in every question; a pool or a job too (*POOL_0[1-3]*). The signs `.*`, `\d`, `[1-3]`, `(a|b)` and `|` are read. It becomes the names that it matches, up to 100, in the sources that you may query. No name is written so, more
  than 100 are, or the form is another one: the answer says it, never the figures of all of them.
* **Several servers at once**: *cpu of srv-lon-\**, *srv-lon-00\**, *all srv-lon*, *the lon servers*, *the servers in London*, *srv-1, srv-2 and srv-3*. One line for each server. The places come from the names of your servers: nothing to configure. A word that is measured stays a measure: *server load* is the load, also when a server is called load-1.
* **Two machines with one short name** (*app-1.paris.example.com*, *app-1.london.example.com*): the chat asks which one. *Both* gives both.
* *Is srv-3 up?*, *are srv-1 and srv-2 up?* say whether they answer, and which one does not. If nothing measures that, the answer says so and gives what is measured there.
* **The servers of an application**: *the cpu of SHOP*, when no CPU metric knows SHOP and the map knows its servers.
* **One table for several figures**: *cpu, memory and disks of srv-lon-\*, any down?* gives one line for each server and one column for each figure, and first the servers that are down now. Until now a fourth figure was left out without a word.

**A question that is not clear**

* **The chat asks which metric, which dataset or which field**, only when neither the words, nor what the team taught, nor the conversation settles it. Two to four choices, each one a whole question. Answer *2*, *the second one*, or a word of it. The choice is remembered for the next time, for the people who may read that source.
* A word alone (*the queue?*, *transfers?*) gives the figures that can be asked of it.
* *What metrics on servers?*, *which error categories?*, *tu sais quoi sur les transferts ?*: what there is, with its values, and what can be asked.
* **A correction is read as one**: *no, last week*, *I mean the transfers, not the jobs*, *sorry, the transfers, not the jobs*, *non la semaine dernière*, with or without the comma. The rest of the question before (its day, its server) stays.

**Only what was asked**

* **Fixed: a second column that nobody asked for.** The LLM gave one figure for each source that it saw: *failed transfers by application* had a column of failed jobs, and a question on one application had one that counted all of them (*batch jobs*). A figure that says less of the question than another one is left out.
* **"The CPU of the servers where the most jobs failed"**, *incidents of the applications that fail the most*: both figures side by side. The two sources must have the same names; when they have none in common, the answer says so, and does not let you compare a figure with 0.
* *Transfers and runs of SHOP*: each part is read in a source that has SHOP.
* A server or a value that the LLM invented is not a condition.
* **Jobs and CPU of the same servers**: *failed jobs and memory of srv-lon-\** reads OpenSearch and Prometheus, and both figures are of these servers. The names that the LLM forgets are put back.
* A comparison that has 60 hours shows the last 24, and says so.
* *The exports of SHOP time out, what is the memory like?*: when a figure is of everything beside one that is of SHOP only, the answer says it.
* *The disk / of srv-3*, then *and /data?*: the other disk. It gave the first one again.

**For programs** (`/ask`, the MCP server)

* **`limited_to` and `not_limited_to`**: the conditions that were applied to every figure, and those that could not be. A program sees at once that *for SHOP* was lost.
* `unclear` comes with `choices`: whole questions, each one gives an answer when it is asked alone. One period, written the same way everywhere.
* The names of the figures are those of the question, no more *documents*.
* *Is srv-3 up?* names the missing right to a person who may not query Prometheus: it was answered from a dashboard on other servers.
* A person without any right on the data gets `not_allowed` for a word alone too (it was *not found*); a figure that is only in a database that they may not query is said, with the name of the database, also when two figures are asked at once.
* `mcp-server/`: the descriptions of the tools and the README say all of this. Copy `server.py`; the old one works too.

Measured (the lab, 2026-12-29): 5,409 unit tests passed, none failed, 97.0 % of the lines and 91.9 % of the branches; 30 more for the MCP server, 22 in a browser. 260 earlier questions, read again with the same answers of the LLM: 247 the same as 0.20.1; the 13 others were read one by one: 11 have other words, a better answer, or two figures where one word has two meanings; 2 follow-ups have no recorded answer of the LLM and could not be compared.

**36 questions and conversations written by another model, on servers, their names, jobs, transfers and incidents, on a platform where the names of the servers are written in several ways. Asked once to 0.20.1 and to a build of 0.21.0, before the corrections below, without any memory of earlier questions:**

| | 0.20.1 | 0.21.0 (that build) |
|---|---|---|
| Right | 8 | **23** |
| Right figures, with a part missing or a wrong remark | 3 | **4** |
| Not answered, or in part, and it says so | 17 | **4** |
| Wrong without a word | 8 | **5** |
| Half of the answers in | 14.6 s | **7.7 s** |

* What these figures do not say: the set is mostly on servers and their names, where 0.20.1 was weak, not on every question. The person who wrote the program read the answers; the versions were mixed and the scores were closed before the key was opened, but the sentences often give the version away. Two questions are close to
  practice ones: without them, 21 right of 34 (8 before).
* **Corrections came after this set, and it was not asked again**: *and /data on srv-3?* gave the first disk again; a corrected question lost its day; *any down?* was left out after three other figures, three times; the memory of all the servers stood beside the errors of one job without a word; *cpu and memory of srv-lon-\** gave one
  average for all of them. The regular expressions other than *srv-lon-.\**, lists of more than six names (only six were read), the star after a digit, *are srv-1 and srv-2 up?* (it spoke of the first one only), the mixed questions on the same servers, the single table for several figures, the servers that are down said first, and the rights for several figures at once came after it too. Each was asked again by itself and is right; the 260 earlier questions were read again after them.
* 45 practice questions, with the right figures taken straight from Prometheus and OpenSearch, on this version: 42 right, among them 12 of the 13 on regular expressions, groups, lists and mixed questions; two read a vague question in one of its two senses, one is the first of the list below. The LLM server restarted during this run: the two questions it cut were asked again.
* Several programs at the same moment were not measured again: that part did not change since 0.20.1.

**Not good yet**: *total runs yesterday of srv-1, srv-2* is answered with what links the two servers (*runs of srv-1 and srv-2 yesterday* is right); *are the compute nodes of SHOP slow?* reads the response times of SHOP, not its servers; *is app-1 paris busier than app-1 london?* asks which app-1, though both are named; *the difference between srv-3 and srv-3:9200* gives the tasks of one server, and does not say that a port makes no other server; a question that goes on
from an answer (*at peak?*, *or all day?*) can be read in another source, whose durations are not the same: look at the line *Source*; *the status of the grid*, *the boxes that run SHOP_PURGE*: a page or a list of names, no figure; a question typed in capitals can take a word for a value (*FREE
MEMORY*, when MEMORY is an error category: the figure is right, the remark is not); the LLM sometimes splits a figure that nobody asked to split; a wrong letter in a long English word is not always corrected; a person who may not query Prometheus and asks *failed jobs and memory of srv-3* can get *memory errors* from an index beside the jobs: the title says it, the missing right is not said. The same person gets *Normal* for *how is srv-3?* when only a dashboard on other servers could be read (*is srv-3 up?* does say the missing right); *failed runs of srv-1 and the cpu of all the servers* gives the CPU of srv-1 only; *heap used and heap max* gives the usage twice (as in 0.20.1); the LLM sometimes adds a near figure, with its right name; what 0.20.0 lists below.

## 0.20.1 — 2026-12-29

**When a question names its fields, its condition or its server, the data are asked, and asked again in another place before "nothing" is said.** Same tables (v24), same settings: install the wheel on every host, `superset supagent init` once, restart.

**Errors, with a condition and the fields to show**

* **Fixed: the fields that osagg computes could not be asked** (0.15.0 to 0.20.0). Their type is `varchar`, which was missing in a list of types: a label of the business day, for example, was *no field* of its index, and each question that named it was refused. A
  type that is not known is a text now.
* **Fixed: one condition that was refused lost the whole question.** The LLM writes *DAY = today*, *CATEGORY != null* or a field that does not exist beside three right conditions: nothing was read, and a page of the team was given. What is right is kept; what cannot
  be applied is left out, and the answer says so. Dates are read by the program, *is not null* is understood.
* **What you type on a field is applied by the program**: *STATUS = FAILED*, *for the position label D*, *REGION != EMEA*. It is in each figure, whatever the LLM filled in, or the answer says that this source has no such field. If the LLM gives no form at all, the
  program makes it when the question says enough.
* **A sentence that explains is not the question**: *The fields of the errors are STATUS, CATEGORY and DAY_LABEL. Give me today's errors*. The first sentence guides the reading, for the whole conversation; until now its words were searched as if they were asked.
* **"Show me their categories and their descriptions"**: the total, how many of each category, then the last ten records with the fields that you asked. Works after an answer too: *and their descriptions?*
* When no record has the value that you typed, the answer says which values there are. The condition is never dropped in silence.
* The value is read as the data write it (*STATUS = failed* is FAILED; it counted 0), also in another form (*CATEGORY = timeouts* is TIMEOUT, and the answer says how it was read), and a part of a field's name is enough when one field only has it (*REGION* for SALES_REGION).
* **A list is one list**: *the last 5 failures with their error message and their server*, *list the failed jobs of yesterday*, *the last errors, with the details*: the records with these fields, no split that nobody asked.
* Other ways to explain are understood: *for failures I look at A, B and C*, *what matters is ...*, *ce qui compte c'est ...*. A message that explains and asks was sometimes only *noted*, and not answered.
* What happened to you is not the question: *Show me today's errors. I got the alert this morning.* is about today.
* **Fixed: the last failure was not the last one** when the errors have thousands of different texts: only the most frequent ones were compared.
* A label that moves every day (D, D-1) is not compared with last week, whose records have another label now: the answer said *not there before*.

* **Fixed: the word "error" in the name of a field was read as a condition**: *the jobs for DAY_LABEL D-1 by ERROR_CATEGORY* counted the failed jobs only.
* What was asked to be shown of each record, and cannot be (a metric, several figures at once), is said.

**The CPU of a server**

* **Fixed: the word "server" was taken for a name** when an application of this name exists in the metrics: the CPU was asked of *application = server*, and there was no data. The words server, host, application, job say what the name beside them is.
* **A server that is not among the learned names is looked for in the metrics themselves**, then its CPU is read in a metric that has it. With or without its domain (*srv-3*, *srv-3.example.com*), and with several exporters on several ports.
* **An empty reading is followed by another one**: the metrics that do have this server are asked, and the figure is read there; the answer names the metric when it is one of your own. When none gives it, the answer says which metrics the server is in, or that none has it.
* *And for srv-4?* after *I do not know srv-3* asks the same figure of srv-4.
* The CPU is in a Prometheus that this person may not query: said at once, with the name of the database. It took half a minute, and ended with the nearest field with *cpu* in its name.

**The next question**

* **Every way to say "the same" is understood, without the LLM** (under a second): *do the same for STOCK*, *can you give me the same thing for srv-4?*, *same but yesterday*, *same for all the servers*, *fais pareil pour STOCK*, *et la même chose hier ?*. *Same for STOCK* worked; *do the same for STOCK* gave
  how STOCK goes, which is another question. The list, its columns, its split and its conditions stay.
* *And for this server yesterday?*, *et pour ce serveur hier ?*: the server of the question before. All the servers were read.
* A condition alone (*use DAY_LABEL D-1*, *only STATUS = KILLED*) is added to the question before; the application was lost.

**No page in the place of a figure**

* When figures are asked, a page of the wiki or of a git repository never answers. The answer says what was looked at and why nothing was read; the page is one link under it. Questions for a page (*whom do I call*, *what is the procedure*) are answered as before.

**For programs** (`/ask`, the MCP server)

* **The same message needs the LLM once**, also when it explains its fields, or when a panel of a dashboard has these words as its title: these were read again by the LLM each time. 1.5 s in place of 8 s on our lab.
* The MCP server waits up to 40 seconds for its turn when many programs ask at the same moment (it gave up after three tries). Update `mcp-server/remote.py` if you use it with several assistants.
* The same agent, so all of the above; the records are in `table`, with `asks: records`. When the person has no right on the database that has the answer, the status is
  `not_allowed` (it was *no_data*), with the right to give. Update `mcp-server/` too: it describes this status.

Measured (the lab, 2026-12-29): 4,922 unit tests passed, none failed, 97.0 % of the lines and 92.0 % of the branches; 30 more for the MCP server, 22 in a browser. 260 earlier questions, read again with the same answers of the LLM: 254 the same as 0.20.0, six with other words (where it looked, a title, which of two identical databases), no figure changed.

**24 conversations (38 messages) written by another model, on what was reported: fields that are explained, a condition on a field, the CPU of one server, errors with their details. Asked once to each version, on a platform made like the one where it failed:**

| | 0.20.0 | 0.20.1 |
|---|---|---|
| Right | 14 | **33** |
| Not answered, or in part, and it says so | 11 | **2** |
| Wrong without a word | 13 | **3** |

* What these figures do not say: the set is only on what was reported, not on every question. Six messages only explain fields: without them, 28 right of 32 (14 before). The person who wrote the program read the answers; the versions were mixed, but some sentences exist in 0.20.1 only and give it away.
* **Four corrections came after this set, and it was not asked again**: the three wrong answers (*and for this server yesterday?* read all the servers; *with STATUS FAILED, show CATEGORY and REGION* gave the number only; *the jobs by ERROR_CATEGORY* counted the failed ones, because of the word *error* in the name of
  the field), and one that is counted above as *it says so*: *CATEGORY = timeouts* explained that the value is TIMEOUT, then gave 0, where 0.20.0 gave the right number. Each was asked again by itself and is right.
* Time: a question that needs the LLM takes 7 to 27 s here (8 to 36 s with 0.20.0). The next questions of a conversation take 0.5 to 2 s when they do not need it, and fewer of them do.
* Many programs at the same moment, on questions that were asked before: 24 at once, 72 of 72 answered, half in 4.3 s, the slowest in 40 s; a page of Superset still took 0.02 s.

**Not good yet**: a question on one application, when several indices hold jobs, sometimes gets a second column that counts **all the applications** under another name (*batch jobs*); the column of the application is right, and the line *Source* says what each one counts; an explanation written with *I use ...* is not always noted (the next question is answered all the same); what 0.20.0 lists below, except the conditions on fields.

## 0.20.0 — 2026-12-28

**A question goes to the metrics and the indices; a dashboard is read only when you ask for it. Charts in the conversation.** Same tables (v24): from any version, install the wheel on every host, `superset supagent init` once, restart.

**The data first, in every case**

* A dashboard whose title looks like the question (*Failed jobs*, *Jobs status*, *CPU usage*) took it, and so did the words *chart* and *graph*, and the word *status* beside a value. All of these are asked of osagg and promagg now.
* **When the data were not asked, the answer says why**: the LLM did not answer (with its reason), it does not fill in the form, this person may not query the database, nothing is learned of it yet. Until now a dashboard was read in their place, often
  without a word. The dashboards that come near are buttons under the answer.
* A dashboard is read for *how is production?*, *analyse ...*, *the dashboard ...*, *any problem on ...*, and for a platform that has only dashboards.
* *Overview of SHOP*, *diagnose srv-3*, *health of srv-3* are what *check srv-3* is: these verbs were taken for the name of a figure.
* An LLM server, or a gateway before it, that takes neither a JSON schema nor tools: the form is asked for in plain text. No question reached the data there.

**The rights of each person**

* **Fixed: what a person with fewer rights was given became the answer of everybody** (0.18.0 to 0.19.1). The chat keeps which source it chose for a question or a figure. A person who may not query Prometheus asked for the *CPU* of a server and got the hours of CPU of an index of jobs, the only thing they may
  read; from then on it was the CPU for the administrator too. Now a choice is used again only for people who may read no more than the one who asked, and who may read the source. What the chat had chosen by itself before is chosen again; what you taught stays.
* **Fixed: a missing right was hidden by a page of the team**. Who may query none of the databases and asked for a figure got *No metric data is available* as soon as a page of the wiki had the words of the question. The answer is now the reason, and which right to give. *Whom do I call for ...?* is still answered from the pages.

**Charts**

* *Chart of the failed jobs by application*, *plot the CPU of srv-3*, *compare SHOP and STOCK in a chart*, *the queue today against yesterday, as a graph*, and *make a chart of it* after an answer. A line over time, a line or a bar for each name, two bars
  for two dates. The next questions of the conversation stay charts. When nothing can be drawn, the answer says so, with the figures.
* **Fixed: a chart that stopped too early** (0.19.0 and 0.19.1 too): the page could receive the first 40 points only of a longer chart, so a day was drawn until 10:00, and a comparison of two servers showed one. The figures in the text and in the
  table were right.
* *The memory of the 5 busiest servers* is five servers, in words and in a chart; it was one average.

**Filters**

* **Said in the conversation**: *for us a bad job is FAILED or KILLED*, *by long I mean more than 2 hours*, *only PROD from now on*. Noted, used in each question after, said in the answer, and never given to somebody else. *Forget that* ends it.
* **A second state takes the place of the first**: after *failed jobs in EMEA*, *and killed in EMEA?* counted the jobs that are failed and killed: 0, in every version, when the field is not called as it is said (*STATUS_INFO* for a status).
* **Said about something**: *for batch jobs, "long" means longer than 4 hours*, *when we talk about tickets, urgent is P1 or P2*, *pour nous, « les nôtres » ce sont SHOP et STOCK*. It is used for that thing, not for the orders after the jobs.
* **A limit that somebody says is the one that is read**: *took longer than 30 min*, *long means over 1 hour*, *running for more than 2 hours*. A ready flag of the index (*LONG_RUNNING = true*, whose limit is another one) was often read in its place, or the limit
  was left out. When a limit cannot be applied, the answer says *Not limited to ...*. A record that has not ended has no duration: for *running* or *open*, it is the time since it began.
* **"Still running right now"** is of all those that run now, whenever they began, not of the last hour. An index that writes a line at each change of status keeps its RUNNING lines after the end: the answer says that they do not tell which ones still run.
* **A name that nobody said is no condition**: *how many jobs in EMEA* was of two servers, because a page of the team names them for something else.
* **The next question**: *now only for SHOP* keeps the period (*now* made it the last hour), and *and how many are still running?* after the failed ones is of those that run, not of both.
* The CPU of a server is its CPU, whatever the LLM adds about the modes (*mode != idle* gave the average of each mode).
* **Taught as people write it**: *An abandoned job is STATUS = KILLED*, on the page *Teach*, was cut at the sign `=` and kept as the meaning of *An abandoned job is STATUS*.
* A word of the glossary counts only for an index where it can be true: *late* of the reports was told for the orders too.
* **Written in the catalog**: *a heavy job is a run with DURATION_S > 7200*, *an abandoned job is STATUS = KILLED* are applied wherever you wrote them: in a rule, in the description of the index or of the field, in the glossary, in a saved metric, beside the codes
  of a field (*2 = failed*). Until now only the first 100 characters of a description (180 of the first index) and the first 240 of a rule were given to the LLM, with the two rules that have the most words of the question, and it made the limit up. The rule
  that explains the unusual word (*heavy*) comes first, and the sentence with the condition is given, wherever it is in the text. A long description that you wrote is searched whole.

**The opening page**

* Only *How is production?*, when its dashboards are chosen, and the questions you add with their own dashboards: *Settings → What the chat does → More ready questions* (`light.questions`).

**Is it ready?**

* The LLM fills in a real form (it was asked to say *OK*), one real query runs on each database, and a new line, *Rights*, names the roles that have the chat and may not query the data: people who have only such a role got dashboards, whatever they asked.

**Measured** (the lab, 2026-12-28): 4,655 unit tests passed, none failed, 97.1 % of the lines and 92.1 % of the branches; 29 more for the MCP server, 22 in a browser. 260 answers to earlier questions, read again with the same answers of the LLM: two said more, no figure changed.
**Questions written by another model, each asked once to two versions, read without knowing which one answered:**

* 69 questions to 0.19.1 and to a first build of 0.20.0, on a platform with 16 dashboards titled like questions: right 27, then **35**; limit said 18 and 18; wrong without a word 24, then **16**. 15 answers better, 4 worse.
* 26 others, on limits, meanings and follow-ups, to that build and to the next one, with the corrections of *Filters* above: right 10, then **13**; limit said 9, then 6; wrong without a word **7 and 7**. A small set: it shows no fewer wrong answers.
* After them, four corrections that no exam measured: a finished job is not counted for one that still runs; the whole chart reaches the page; a choice made by a person with fewer rights is not everybody's; a missing right is said. They were found by looking at the pictures and by asking as
  people with fewer rights: the exams read the figures, and were asked as an administrator.

Half of the last 26 answers took 11.1 s at most, nine in ten 17.5 s.

**Not good yet**, seen in these exams: the regulatory reports taken for the daily reports of the chat (*combien de rapports ont été livrés en retard ?*); a list that is only mentioned (*our critical applications*, when nobody wrote which ones) is said to be read, and is not; a limit
on the time that tasks wait, which no source holds, lost without a word; the load of a pool read as its number of tasks; a team that the data do not have replaced by another; *we call a server dead when it is down* is not noted; a typing mistake in a date (*yesterday insted*).

## 0.19.1 — 2026-12-26

**The figure of one question given to the next person is corrected; one short question back when a word is not known here.** Same tables (v24), same settings: from any version, install the wheel on every host, `superset supagent init` once, restart.

**Fixed: a figure of one question given to the next person (0.19.0)**

* After *how many orders this week in France?*, the next *how many orders yesterday?* could be of France only, with nothing but the line *Source* to say it. What is kept for everybody holds no condition of one question any more, and what an older
  version kept so is not used again.
* A percentage against a period that the source holds only in part (the data begin on the 18th of last month: *this month against last month: +166 %*) is not given any more: the answer says from which day the source has records. So does a period that
  begins before the data.
* *Is any server down?* and *how many servers are down?* are of the servers that did not answer; they gave everything that had gone wrong. *What is new?* was limited to the records whose status is NEW.
* *Is the database fine?*, when its source has no record in the period, is no *nothing unusual* any more: *no record, nothing says how it goes*, with the day of the last one.
* **A region, a country or a zone in small letters is applied** (*failed runs in emea*): next to a status it was dropped, and the answer was of all the regions.
* **What an answer is not limited to is said before the figure**, no more under it: *Not limited to SHOP: nothing in these figures says which one it is*.
* With no LLM configured, a question with an unknown word stopped with an error.

**Asked back, once, when a word or a name is not known here**

* A word that nothing here has (*voyages*) is looked for among what is measured. One thing it can be: it is read so, and the first lines say which. Several: *which one?*, one click each. The choice is known afterwards, for everybody, and can be changed in
  *Teach*. A report never waits for an answer.
* **The choices look like links** (they were grey, like a comment).
* **Every question back has buttons**: the names that can be meant, what can be asked instead of what it cannot do. The tools API and the MCP server give the same choices as whole questions.
* A part of a name (*is the DAILY_PNL report out?*, when the data say DAILY_PNL_OFFICIAL) is read as the whole name, and the answer says so; several names have it: *which one?* It was lost, and everything was read.
* *And the pending ones?*, when the records just read have no such state: the states that they do have, one click each. Another source with this word was read in their place.
* Two indices have the records asked (*the failed jobs*): the answer is of one, and the same question of the other is the first suggestion under it.

**Questions**

* **As people write names**: *new york*, *north sea*, *srv west 9*, *France*, *German orders* are NEW_YORK, NORTH_SEA, srv-west-009, FR and DE when your data have these values.
* **Limits in words**: *are the servers overloaded?*, *is srv-3 full?*, *did we run out of licences?*, *which pool is close to its limit?* are answered by yes or no and by names, each one at its highest moment: an average hides a peak.
* **Which servers went above 90% CPU?**, *when will srv-3 be full?*, *all the failures of yesterday* are read by the program: one second, and the same answer each time. The *90%* of a limit made the LLM look for a share.
* *Still running for more than 5 hours*: those that began before. When the source writes one line for each change of status, its *RUNNING* lines stay after the end: the answer says that it cannot know, no more 300,000 jobs that run.
* *Failed twice on the same day*, *three times in a row*: when the figure does not hold it, the first line says so. *Average number of items per order* is one number, no list of forty orders.
* *Are there late reports?*, *did any job fail?* begin with yes or no, before how many. *The last 10 trades*, of dates without hours: the order within a day is said not to be known.
* *Since when?* after the state of a server that is as usual asks back: of which of its figures?
* **Is it out? Did it finish?**, of one report or one job by its name (*is the DAILY_PNL report out?*, *was it delivered?*, *did VAR finish last night?*): yes or no, when, how much later than usual, and its last status. A run that ended and
  failed is a *no*; when the last one is of another day, the answer says *nothing today yet*. It was *Normal: nothing unusual*, on a day the report was late. No LLM.
* *Is the batch ok?*, with 3 failures where 0.5 is usual, was *yes, this is normal*: it begins with *Not quite*, and the failures.
* **How a word was read**: *stuck* is no status of your data and was counted as RUNNING: the answer says so. *On a weekday*, *during office hours* were lost without a word: the first line says that they could not be applied.
* **A name alone goes on with the last figure**, whatever it names: after the PnL of one desk, *WOOL?* is its PnL, *flash or official?* shows both, *compare to WOOL?* puts them side by side. Only an application or a server was seen to go
  on; a desk or a status gave a list of dashboard figures. The names compared stay compared at the next question: they could become all the names, without a word.
* **None is an answer**: *the books above 90%*, when the highest is at 89.6%, is *none, the nearest is 89.6*, for a count, a highest or an average, in all or for each. It was *no data in this period*. When there are such records and none has the value yet (the time to
  resolve the tickets that are open), the answer says that: *no value yet, 63 records are what is asked*.
* *Which part of the orders came back?* is a percentage: *part* was taken for a field. *Which reason came back the most?*, *the main reason?*, *by reason?* after a figure are of its field REASON, at once and without the LLM, in French too.
* **How a subject goes**: *did the night batch finish?*, *anything weird with the orders?*, *what's up with the tickets?*, *ça va les commandes ?* give its number and what goes wrong in it, beside their usual. *What's up with SHOP?* is the state of SHOP.
* **The last one, the first one**: *how long did the last run take?*, *how late was the last report?* give its number, its name and its date; *the first trade today*, *the oldest ticket* say when it was, also of a figure that is known. A date without
  hours is *yesterday*, no more *47 hours ago*.
* **At what hour**: *what time did the batch finish last night?*, *when did VAR start?*, *at what time is the report due?*, *when does it finish usually?*, the hour the records say, day by day over a week, beside the
  usual hour. The answer was that nothing tracks it. *Did it finish late?*, *was it on time?*: yes or no, by the usual hour, when no record says LATE. An hour that nothing says is said so, no more another figure without a word.
* **The records themselves**: *the last 5 failed jobs*, *the 10 oldest open tickets*, *the 3 biggest orders yesterday*: one line each, with its number, whose it is, where, the cause and the state.
* **From one date to the other**: *how long do tickets stay open?*, *average delivery time by country*, when no number says it: the time between the two dates of a record. Another number of hours was read in its place.
* **What is SHOP?**, *what does SHOP do?*, *tell me about SHOP*: what the map knows (its team, its servers, the notes), with no LLM. Then *is it ok?* is the state of SHOP, and *and STOCK?* the same question of STOCK.
* *Is SHOP worse than STOCK?* begins with yes or no. *Is Grafana down?* is of Grafana itself, no more of the servers that one of its panels shows.
* *Is it normal?*: the one that is not normal stands in the first line. *Which desks lose money?*: the first one is *the lowest*, no more *the highest*.
* **How long did it take?**, **when did it happen?** after an answer: of the records just shown, never of another source that has a time.
* **Up or down**: *did the returns go up last month?*, *is it getting slower?*, *is the pricing slow?* begin with yes or no, against the period before or the usual.
* **Computed, no more only said**: an average per customer or per day, a peak hour, an age (*open for more than 3 days*), what is left before a limit, which of two is more.
* *Was that on POOL_B?*, *is SHOP the worst?* after a list: yes or no, and its place in it. *And the failed ones?*, *how many were late?*: the same records, in that state.
* *How many jobs are running?* is one number, no list of twenty pools. What is open now is counted now, also beside a figure of the day.
* A word of the question that the figure does not say is said in the first lines. The unit is no more in the name of a figure (*average duration*, not *average duration s*).

Measured (the lab, 2026-12-26, the installed package): 4,403 unit tests passed, none failed, 97.0 % of the lines and 92.0 % of the branches; 29 more for the MCP server, 20 in a browser. 260 answers to earlier questions, read again with the same answers of the LLM: all the
same as before the last corrections. **Questions written by another model, each asked once to 0.19.0 and to 0.19.1, read without knowing which version answered**: a first set of 58 found a first build of 0.19.1 no better (39 right against 41 for 0.19.0; 12 wrong without a word against 14)
and showed what it had broken. After the corrections, a second set of 58: 45 right against 38, 8 wrong without a word against 18, limit said or a needless question back 5 against 2. 14 questions of it are close to one of the first set; without them, 33 against 28 and 7 against 14, of 44.
Half of these answers took 10.3 s at most, nine in ten 17.4 s, 14 under 3 s. Not good yet: no useful question back in either set, as it asks for a word or a name that it does not know, not for a clear sentence with several meanings. Not measured: a real company middleware or gateway, a platform with
100,000 names.

## 0.19.0 — 2026-12-26

**Made for every day: one agent instead of two, answers that are more than a number, and nothing that stays silent.** Same tables (v24): from any version, install the wheel on every host, `superset supagent init` once, restart. Nothing to learn again from 0.14.4 on.

**Security: row-level security on metrics**

* A metric whose dataset has row-level rules for the person who asks was read whole by the chat, the reports, the tools API and the MCP server (0.13.0 to 0.18.0): PromQL is sent to Prometheus itself, which knows nothing of
  Superset's rules. It is refused now, and the answer says which one and where to open it. So is an index of a family with rules (*jobs-2026.09* of *jobs-\**), and what a dataset made of a query reads. The check is made
  where each connection is opened: no figure, operation or name looked for goes around it. Who has no row-level rule on a Prometheus or OpenSearch dataset sees no change.

**Questions**

* **More than a number**: *since when does PRICE fail?*, *when was the last run?*, *which jobs failed 3 times or more?*, *which servers sent nothing today?*, *why do the jobs of PRICE fail?*, *when will the disk of srv-12 be full?*, *what do you know about the orders?*
* **The errors, wherever they are**: *errors*, *what failed last night?*, *what changed since yesterday?* name no source. The program takes the fields and metrics that say by themselves that something went wrong (a status FAILED, a flag LATE, an HTTP code 5xx, a server
  that does not answer), the ones of your dashboards first, each against its usual. No LLM, nothing to configure.
* **Figures nobody drew**: 24 more formulas of the usual exporters (restarts, processes killed for lack of memory, clock offset, open files, network errors, replication lag, messages waiting, certificates...) are built from metrics that no dashboard shows. What nobody measures is said at once, with the metrics that would say it.
* *Which 5 servers have the highest CPU?*, *which 2 pools had the most failed jobs?*, *quels sont les 5 serveurs les plus chargés ?* give those names, and that many. Before, the number was taken for the thing to split by, or the jobs for the pools.
* **An answer uses the words of the question**: *Failed jobs by pool, yesterday*, no more *Documents in ... where STATUS = FAILED by POOL*. What was read exactly is in the line *Source*. A word of the question that the figure does not cover: the source is beside its name.
* An index whose records had stopped before the period is taken only when no other fits; the answer says the day of its last record.
* An average is called one (*average revenue*, no more *revenue: 131.50 EUR*), and *how long do the jobs wait?* is answered by a time, or the first line says that no source here has one and what was read instead.
* **A figure proves its name.** The LLM chooses a source; the program then checks that every word of the figure is in what is read (*cancelled orders* is STATUS = CANCELLED, not the ones that were not; *pricing errors* is a number, no average latency).
  What cannot be proved is asked again once, then said. A name stands for one figure only: two sources that give another value under the same name no longer share a table.
* **A word of the question that is not read is said**, wherever the program can tell. *Average order amount per customer* needs an amount: when the form of the LLM reads none, it is told so once. *Top 5 users*, when no field names the users, says it on the first line,
  also to the next person who asks the same. One name is one figure: *errors for RISK* no longer has a second column *errors* of everybody.
* **The same question has the same answer.** What was chosen for *failed jobs* is kept: by server, per hour, compared with last week or beside another figure, it is read from the same source.
* **Questions with no subject**: *what's up?*, *it's slow*, *the app is down*, *is everything ok?*, *anything strange?* give the state of production, or what went wrong first.
* **Questions with no figure**: *which region is the worst?*, *compare SHOP and STOCK*, *which application got worse since yesterday?* are read from what fails, as a part of all; the answer says which figure it took and how to ask for another.
* **A link between two figures**: *does the queue follow the number of jobs?* says yes, only a little or no, and draws both over the same hours. It says too that a link is not a cause.
* **Dates that cannot be are said**: *31/02*, *next week*, *at 25:00*. A period of another year shows its year. *09/15/2026* is read as 15 September.
* *How many jobs failed and which application has the most?* gives the total and the ranking; *average per day* gives that average before the days.
* *The RISK application*, when none has this name: the ones that hold it are offered, no figure of all of them is given.
* *Which disks are running low?*, *quels serveurs vont manquer de disque ?*: what is left, down to zero, and when.
* *How often does NIGHT_LOAD fail?* (the part of its runs, on how many days, the last time), *the oldest open ticket?*, *the latest failed job of SHOP?*, *since when is that server's CPU so high?*: a date or a rhythm, no more a number of records.
* *What changed for SHOP?* reads what the sources say of SHOP. *How many are critical?* counts the records that have this value, wherever they are. *Who receives it?* gives the names, not how many there are.
* **What is open is open now.** *How many tickets are still open?* counts all those that are open at this moment, whatever the day they came; it was those of the last 24 hours. A status that a record keeps only for a while (OPEN, PENDING, IN_TRANSIT) is not compared with past weeks,
  whose records have left it. An index that writes one line for each change of status is counted by its period, as any other.
* **Zero, silence and "not found" are three answers.** Zero is written *0* (*none of them is one*). A source that has no record at all in the period says so first, with the day of its last one: *a 0 here is silence, not calm*.
* One word is enough: *cpu*, *disk*, *jobs*. A list pasted in the question keeps its other words. *Did all the jobs succeed?* is answered by yes or no first.
* A source is found by its rare words. One metric that exists for each of 50 applications counts as one.

* **"Now" is now.** The last point of a level (a metric or a Grafana panel) is the end of the period. Its points were counted from the start: over a week, *now* could be 40 minutes old, and differ from the dashboard beside it (0.18.0 too).
* Beside other figures, a name that a metric does not measure shows *–*, no more *0*: an application without a web server has no *0 HTTP errors*.
* **A total is of everything.** Beside other figures, a metric of more than 12 series (the tasks of 20 pools) showed the number of one pool as if it were the total (0.18.0 too). It is the sum of all of them now, and what still comes in several lines is never cut to its first.
* *Free disk space and memory of srv-7*: beside another figure, the disk shown is the one nearest to its end, by its name (*/data, the worst of 2*). It was the first of them.
* *Is production healthy?* is the state of production in any words; it could read one index. *Will it last until next week?* says when it is full.
* **In French too**: the plurals (*tâches*, *factures*) and thirty more words of the trade (*revenu*, *solde*, *seuil*, *dépassement*, *contrepartie*...) reach the English names of your data and the rules of your team.
* A sum has its unit: *614,831 EUR*, *6.97 h*.
* The answer is in the language of the question: *average revenue by country* after a question in French was answered in French.
* *Par priorité*, *par catégorie* find PRIORITY and CATEGORY; *only in EMEA* finds a longer field such as SALES_REGION.
* *Will we run out of licences?*, *when will the pool be full?*: the limit is found by itself in the metric beside it (*tokens in use* and *tokens total*, *connections active* and *connections max*).
* Three failures of a job that had none in the weeks before are news: they were *All normal: 3, usually 0* in the panels, and unusual in *what went wrong?*. One rule for both now.

**Easy to read, easy to go on**

* **A conversation is followed as people talk.** *Its errors*, *their memory*, *who receives it?*, *who uses this pool the most?*, *which one is the slowest?*, *which country has the most?*, *the same for STOCK*, *and by region?*, *the ones of yesterday*, *sum it up*: the
  name, the figure and the period are the ones of the answer before, and most of them need no LLM. After *I found nothing about X*, the next question is told so at once. What a follow-up asks and the figures do not say is looked for in the same source first, then said.
* **A short follow-up is first written as a whole question.** *CPU by server in EMEA*, then *what runs on the first?*, *how is it?*: when the words alone do not say enough, the LLM writes the question whole, the program checks it (no name that nobody said, no word
  of yours lost), and the answer ends with *Read as: what runs on srv-7?*. A wrong reading is seen at once, and you say it with your own words. It takes 2 to 10 seconds more; the usual follow-ups (*and yesterday?*, *by region*, *why?*) do not need it.
* *The first one*, *compare the top two*, *split it by channel*, *break it down per team*, *how much is that per order?* are read by the program, from the answer before: the same words give the same thing each time.
* **What you do to an answer is done to that answer**, by the program: *remove SHOP*, *without srv-1 and srv-2*, *all except EMEA* (a first question can say it too: *failed jobs by application except SHOP*), *just the first two*, *and the least?*, *the best one?*, *are they late?* (how many of them, and of how many), *when was the peak?* (by hour or by day), *which one is
  getting worse?* (against the period before, what moved most first), *for what reason?*. Before, *remove SHOP* could keep SHOP alone. After the state of production, *what is the most serious?* and *what should I do?* are answered from the figures of that state.
* *Best country?*, *and the worst zone?*, *which ones were late?*, *by how much?* are of the answer before, no more a new question on everything that fails. The best of the failures is the lowest, the best of the orders the highest.
* *And the total?*, *add them up*, *what is the average?*, *and the maximum?*, *yesterday's total?* calculate again what was just read, in a second. They gave the same answer a second time, without a word. *And the average?* after a list of numbers is how many each name has.
* **Two words are enough**, and the LLM is not asked: *and the trend?*, *is it going up?*, *as a chart* (up, down or stable: the last 7 days against the 7 before, then each day), *in %*, *what share?*, *is it a lot?*, *is that normal?*, *for each zone*, *the opposite*, *which one is the worst?*,
  *how come?*, *are you sure?*, *again*. *By status* after the failed jobs is of all the jobs. What cannot be done is said at once: an average has no part in %, one figure has no order, *remove PRICE* from a list where nothing has this name.
* **All the names of a follow-up, and no other.** *And for FR and DE?*, *only FR and DE*, *compare FR and DE*, *in EMEA* are of the figure before, whatever field holds the names. Only the first name was read. After a table of days, *and for FR?* shows the days of FR, without a column of zeros for each other country; *by channel* after two countries is of these two.
* **A name is applied, or it is said.** *And in EMEA?* after the orders, that have no region: *Orders: no region here. It has: application, status...*, at once; the name does not follow the conversation. *DE*, *IT*, *BE* in capitals are names, no words of the language. *..., for WEB only* was read without WEB when a dashboard has *web* in its title: a known figure is now used by itself only when every word of the question has its place.
* **A delay is no failure.** *Late batches* could count the failed ones, or all of them, under that title. A count is called late or failed only when what it reads says so; else the LLM is told which source does, and the answer says what was not found.
* **A limit is of the highest moment.** *Which servers went above 90% yesterday?* was judged by the average of the day: a server at 92% for some hours was *not above 90%* (0.18.0 too). Each one is judged at its highest moment now (at its lowest, for *below 10%*), and the answer says so;
* *in %* after *only these two* says that the parts are **of these 2**, and after *without that one* that they are without it: "55% of all failed jobs" was written where it was 55% of the two.
  *on average* and *now* are still what they say. *Less than 5 GB* is five gigabytes: it was compared with 5 bytes. *Older than 3 days*, *au-dessus de 90 %* are limits too.
* **One bad night is no trend.** A disk that was full for six hours last night was *full in 34 days*. The pace is the middle one of the last 7 days now, and the answer says when the disk was already close to its end in these days.
* *Disk of srv-12 per day* is of its fullest disk. It was of any one of them, and the full one could be missing (0.18.0 too).
* **What was not calculated is said first.** *Requests per second at the peak* gave the number of the whole day under that title; *per second*, *at the peak*, *on average*, *median and maximum* are calculated, or the first line says that they are not.
* *The last successful run* reads the runs that succeeded: *successful* did not reach the value SUCCESS. A condition such as *ORDER_ID = \**, that no record has, is refused: it gave 0.
* A condition of the LLM is read however it is written: *CHANNEL=WEB|CHANNEL=APP*, *A=x or A=y*, *A in (x, y) and B=z*. A right form was refused before for its spelling, and the nearest other figure was shown.
* An answer keeps the words of its own question: an English question had the French titles of the first person who asked for that figure.
* **Short names no longer break a question.** In *orders in FR and DE*, taking *DE* out also took it out of *orders*: the subject was lost, another index could be read, and the answer was remembered for *orders in FR* too (0.18.0 too). A name is taken out as a word now, and a question is remembered with all its names.
* **Every name of the question counts, whatever the LLM writes.** *Failed jobs of A and B* gives a line for each, also when the LLM left one of them out of its form; *of A or B*, *together*, *the total of*: one number for both. Before, the first name alone could be read, or *zone = NORTH and zone = SOUTH*, that no record is: 0 (0.18.0 too).
* *Orders per day* without a date is the last 15 days, *per week* the last 8 weeks (it was the last 24 hours: two lines). No *0* for the days before the first record of an index, and the answer says when it begins.
* **Only what was asked.** *Orders by country* shows the orders: no more their returns and shipments beside them because those indices were near. *How is the pricing going?* still shows its figures.
* **After a table of days, the figure goes on, not its columns.** *Failed jobs by pool*, *per day*, then *by region*, *in %*, *the total?*, *why?* are all of the failed jobs, as they were asked.
* **What you do to an answer can have its own date**: *in % last week*, *the total of last month?*, *when was the peak this week?*, *is it worse than yesterday?*, *compare*. They took the date of the answer before, or ten seconds of the LLM.
* Names with the same value come in the same order each time.
* *How long does it take normally?* is of the last 30 days, no more of today. When the last 24 hours had nothing and 7 days were read, what follows is of these 7 days too.
* **An error in the agent is told as one**: whose fault it is, what to do now, and for the administrator the number of the answer and the place in the code. Before, the chat showed a line of Python.
* **The figure first, on one line; the rest on request.** A table comes when there are several lines, a small picture when it says it quicker (one figure over time, one part of a whole). The details, the source and the exact calculation are one click away.
* **What to ask next.** Under each answer, at most three whole questions that can be answered here: the memory of that server beside its CPU, why so many, by whom. One click asks it.
* **A slip is read as it was meant**: *failed jobs yestarday* is about yesterday, and the answer says *Read as: yestarday = yesterday*. The words of your data and the ones the team taught are never touched.
* **Periods as people say them**: *from 01/09 to 15/09*, *last business day*, *in September*, *second quarter*, *week 38*, *month to date*, *same day last week*, *les 3 derniers jours ouvrés*. The answer says the dates that were read. A period that is not understood
  is said in the first line; before, the last 24 hours came in its place without a word.
* **An unclear question gets choices, not a guess**; an order (*restart srv-3*) is refused with what can be asked instead; what nothing here says is said plainly, with the page where the team can teach it.
* **What ranks is read first**, with its bars beside it: *9.27%*, then the numbers it comes from. Two figures of different scales have a small picture each, never two scales in one.
* *Is it normal?*, *is it slower than usual?*: **yes** or **no** first.
* *Tickets opened yesterday* are all the tickets of that day. Before, *opened* was taken for the status OPEN.
* The pages were read again one by one, as someone who opens them for the first time: fewer words, fewer buttons, what is rarely used is folded.

**The exporters of a production platform**

* **The daily checks are ready for each of them**, in a question or in *what went wrong?*: servers that do not answer; exporters that do not answer; systemd services in failure; **Oracle** (answers, tablespaces, sessions of the maximum, ASM); **PostgreSQL** (answers, connections of
  the maximum, replication lag, longest transaction, deadlocks, size); **MongoDB** and **MySQL** (answers, connections, replication lag); **Redis**; **blackbox** (what does not answer, response time, certificates); **Loki** and **Mimir** (requests in error, response time, what they refused).
* **A server is down when none of its exporters answers.** Before, one stopped exporter was enough to call its server down. An address checked by a probe is no server.
* **How is srv-1?** One question reads its state (down first), its processor, memory, disks, its databases and probes, each against its usual and its limit.
* A figure is read where the server is: two Prometheus or several Mimir tenants count as one, and Windows and Linux servers are ranked together. A server written with another port in each exporter is one server.
* *Which metrics are used?*, *which ones are unused?*, *which metrics do you have about disks?* are answered from what your dashboards and questions use.
* **What nobody looks at stays behind**: what an exporter says of itself comes last, what your dashboards show and what everybody asks comes first. A metric written by its name is always found.

**Every day, also when something is down**

* Each source has its own threads: one that hangs keeps nothing from the others. A silent LLM or a silent source costs one wait, never several.
* What was not read is said under the first sentence. One of several figures is never given as the whole answer.
* **A slow LLM is waited for, and asked once.** Before, it was stopped after 25 seconds and asked again from the beginning, on a server that others had made slow: one question in thirteen on a busy day, and one in forty was
  never answered. Now it has up to 90 seconds, the page says that the LLM is busy, and a model that got lost is known by the length of what it writes. An answer to another program keeps its own limit (`api.seconds`).
* **An answer whose process dies is begun again by itself** (a worker killed for its memory, a server restarted), and so is a daily report that nobody looks at. Once only: a question that kills its process does not kill the next ones. Before, the page waited six minutes and said that the answer was lost.
* **What the team taught is watched**: an index renamed, a field gone, and the figure can no longer be used. *Check everything*, the Teach list and the answer itself say it, with the reason. Before, another figure came in its place.
* For other programs, `ask` gives a `status` (`answered`, `partly`, `unclear`, `no_data`, `not_found`, `refused`, `unavailable`), the `choices` of an unclear question and the `next` questions, in its data and at the end of its text. Its description names the
  figures that can be read on your platform, so an assistant that knows nothing of it asks the right thing. Questions wait for their turn (20 seconds) before they are refused.

**Corrected**

* **A restore could delete the backup it was restoring** (since 0.11.0). The present state is saved first, and that save removes the backups that are too old (30 days) or too many: also the one asked for, when it was one of them. Nothing was put back, and the file was lost. It is kept now, and read even if a worker's cleaning removes it meanwhile.
* The chat did not read the notes (`/note`) nor the guides of the catalog. It does.
* `time_field` written in the catalog for an index was not used. It counts at once, and wins over what the learning found.

**Smaller**

* **The full agent is removed.** The package holds what was called the *light mode*, on by default since 0.13.0. If you had switched the light mode off, stay on 0.18.0.
* 46,000 lines of Python instead of 102,000; 141 settings instead of 292; 22 tables instead of 41; the pages' scripts are half as long.
* **Its 19 tables stay in the database, unused**, so that you can go back. `superset supagent old-tables` counts them; `--drop` removes them for good.
* Commands, settings and pages of the full agent are gone with it: memories, categories, charts written by the agent, its evaluation, the second reranking of the search. A setting that no longer exists is left out without an error.
* Two kinds of catalog entries that nothing reads (*relationships*, *checks*) are no longer offered. The ones you have stay in the list, marked *not used*.
* The guides are rewritten: one page to install and start, one for every page, one with all the settings.

Measured (the lab, 2026-12-25): 3,575 unit tests passed, none failed, 97.2 % of the lines and 92.3 % of the branches; 29 more for the MCP server, 20 in a browser on the installed package. 177 first questions asked through the chat, one at a time,
with a local model of 35 billion parameters and nothing taught: half of them took 10.6 s at most, nine in ten 17 s, 47 needed no LLM (under 3 s). 171 questions that go on from an answer: 121 needed no LLM (*only these two*, *in %*, *and the trend?*:
nine in ten of these in 1.6 s); over all of them, half took 1.3 s at most, nine in ten 15 s. Questions never seen before, four sets, each asked once and read by hand: 27 of 41, 23 of 41, 25 of 41 and 30 of 48 gave exactly what was asked; of the 18
others of the last set, 8 were partly right, 4 were read another way that the answer shows, 6 gave a wrong figure without a word. What caused these 6 is corrected in this version, and the set was not asked again. Ten people at the same time (with a
stand-in for the LLM): 20 answers in 34 s. With the LLM, Prometheus or OpenSearch refused or hanging: the answer says it, in 42 s at most, and invents nothing. Upgrades from 0.6.0, 0.11.9 and 0.18.0, and the way back to 0.18.0: tried. Not measured: a
real company middleware or gateway, a platform with 100,000 names.

## 0.18.0 — 2026-12-24

**Questions with several figures, sources and dates; four entries in the menu instead of eight.** One new table (v24): from 0.14.x to 0.17.0, install the wheel on every host, `superset supagent init` once, restart. Nothing to learn again.

**Complex questions**

* **Several figures in one question**, of several sources: *failed jobs and CPU per server yesterday*, *what share of the orders was returned, by country?*, *compare the running tasks with the capacity of each pool*. One table, one line per name.
* **Two dates**: *compare yesterday with last Monday*, *today and yesterday at the same time*, *this week and the week before*. The two periods have the same length; a source read by whole days is read by whole days on both sides.
* **A computation between figures**: a share, a rate, a difference, a sum. It is made on all the values read, never on the lines shown. A ratio of two gauges is the sum over the sum.
* **One line per hour, day or week**: *failed jobs per hour yesterday*, *open tickets and late shipments per day over the last 7 days*. With a few names beside: *sales by channel and by day* has a column for each channel (five at most).
* **Ranks, limits, parts**: *top 5 servers by failed jobs and their CPU*, *is there a server above 80% memory?* (yes or no, and which), *which applications have no failed job?*, *top 3 error categories and their part of the failures*,
  *which application had the biggest increase since yesterday?*, medians.
* **Who does what.** Figures that the team taught, and the ones everybody asks of a server, need no LLM. For the others the LLM fills in one small form, once. Dates, conditions, joins, arithmetic and sentences are the program's.
* **What cannot be answered is said**: *Not answered: "maximum duration"*. The other figures are given.
* **A question asked before in the same words needs no LLM**, on another date or for another server or application: 1 to 4 seconds. Kept two weeks; forgotten when the team teaches something, when somebody says that the answer is not right, or when nothing could be read.
* *How many...*, *number of...*: the data are always asked, no more a dashboard whose title has the same words.
* Counted events of Prometheus are whole numbers (812 failed jobs, no more 811.6).

**The interface: Chat, Map, Teach, Settings**

* **Teach** replaces *Routing* and, for the light mode, *Data dictionary*. One box, one sentence: *failed jobs = runs with STATUS=FAILED*, *late = more than 2 hours after the planned time*, *stock = dashboard Shop*, the address of a wiki page
  or of a git repository, or a question ending with *?* to see where it goes. What was understood is shown before it is kept. One list holds everything the chat was taught: try, edit, remove, undo. The old address opens it.
* **Correct where you read.** Under an answer, *Not right?* opens the sentence that made it: change it, keep it, *Ask again*. *Helpful* asks *Always answer it this way?* and keeps nothing without your click. What readers say is not right waits in the
  Teach list for the AI Editors.
* **Settings are shorter**: Grafana, Kibana and the wiki in one closed part, the runs of the learning in one line. The LLM usage and the Data dictionary are links there.
* An answer uses the team's words: *Failed jobs, yesterday: 6,996*.

**For other programs**

* `ask` gives each figure of a complex question in its `data`: name, value, unit, period, the second date and the change; `route` says what would be put side by side.
* The tool `production_status` is removed (the API, the two MCP servers). *How is production?* goes through `ask`.
* `superset supagent names` counts the names that were learned, and how many are the same metric of several applications. It shows counts only, no name.

Removed: the addresses `/supagent/api/routing` and `/supagent/api/routing/try` (the page's own); `/supagent/api/teach` has their work.

* The conditions of the team's rules reach the LLM in the notation of its form, and each figure of a question has the rules on it. A form that never ends is asked once more; then the answer says that the LLM did not answer, never *not found*.
* The line *Source* says of whom a metric was read (*application = RISK*), as it did for an index.
* On a source with many fields, the field that the question names is always shown to the LLM. Before, the ones used on dashboards could take its place, and the answer was *no source* or another figure.
* A word in capitals that is part of the name of a metric (*HTTP errors*) is no more taken for an unknown name.

Limits: five figures in one question. *Did A follow B* is not computed. Two sources are put side by side by the names they share: a server written in two ways that the map does not know as one stays on two lines. When two sources hold the same thing (failed jobs in two indices), the LLM
chooses one and the line *Source* says which: one sentence in Teach settles it for everybody. An index with *open tickets* by status answers for the status they have now.

Measured (the lab, 2026-12-24, the installed package): 4,589 unit tests passed, none failed, 97.5 % of the lines of the light mode and 97.3 % of the full agent's; 29 more for the MCP server. 28 questions with several figures, sources
and dates, asked through the chat, two at a time, with a local model of 35 billion parameters and nothing taught: 26 gave the expected figures; in the 2 others a second source also holds failed jobs and the LLM took that one, named under the
answer. With one sentence in Teach (failed jobs = ...): 28. Half of them took 14.3 s at most, the longest 21.1 s; 14 of them asked again: the same figures, no LLM call, 5.6 s at most. The 28 fixed questions with the LLM off: 28 right, 13 s at most (up to
28 s for the first ones just after a restart). The 10 that need the LLM: 10 right, 60.7 s at most; in another run 9 by the automatic check, the tenth read by hand and right (it spoke of a pool that one of the two dashboards does show); 118 s once, while the
machine was busy with the tests. Two conversations of five questions: right. Questions never asked before, in rounds of 10 to 16: 50 to 90 % right the first time; what they showed is corrected, except the limits above. Not measured: a real company
middleware or gateway, a platform with 100,000 names.

## 0.17.0 — 2026-12-23

**The monitoring asked by other programs, and a router the team can teach.** Same tables (v23): from 0.14.x to 0.16.1, install the wheel on every host and restart. Nothing to learn again.

**The routing**

* **Routing**, a new tab (AI Editors and Admins): a few words and the source that answers them: *failed jobs* → this index, with `STATUS=FAILED`. It wins over what the program finds alone, in the chat and for other programs. A route
  that says the whole calculation is answered without the LLM, for a server, an application, a period, a "by"; else the LLM completes it, with the route's source first. To an index, a metric or a dashboard.
* **Try a question** there: where it goes, what is calculated, for which period, who decided and why. Nothing is read. Not the right source? One click makes it a route; the form offers the fields and the values of the source.
* **Suggest routes**: the LLM proposes routes for the indices that have none, from their fields and values. Each one is checked against its source; nothing counts before a person keeps it.
* The list is one entry of the *Catalog* (classification *routing*, YAML): versions, authors, *Undo*, and many routes written as text.

**The tools for other programs**

* **An HTTP API**: `GET /supagent/api/tools` lists the tools, `POST /supagent/api/tools/<name>` runs one: `ask` (a whole question in plain words; it finds the source by itself), `route`, `system_map`, `find`, `describe`, `how_linked`,
  `production_status`. An answer has its text and its data: the sources, the period, each figure with its usual value. No tool takes a query and none gives one back.
* **Closed until a caller is made**: `superset supagent api add <name> --user <user>` shows its key once (kept as a hash). It reads with the rights of that Superset user and only reads. `api list`, `api remove`. Settings: `api.at_once`, `api.seconds`.
* **`mcp-server/`** (outside of the wheel): an MCP server in python that needs nothing of Superset, relays these tools, and checks its callers with the company's middleware (signed tokens, introspection, or fixed tokens). It gets its own token as
  supagent does for its LLM: client credentials, client certificate, scope, CA. With its tests, offline and live.

**The chat**

* **The data first, also when a panel has these words as its title.** "How many failed jobs by application?" was read on the panel of that name; it is asked of the index. "Analyse <the panel>" reads the panel, and it still answers when the data hold nothing or the LLM is away.
* **A limit on a number is asked**: *failed jobs that ran more than one hour*, *trades above 5,000,000 EUR*. The number is the question's, put by the program in the unit of the field. A limit that cannot be applied, or on a field whose unit is not known, is said,
  never guessed: *Not limited to "more than one hour"*.
* **"by error category" is the field ERROR_CATEGORY, "which server" the field that names the servers**, whatever the LLM chose. A field that the LLM writes shorter than it is ("duration") is found when one field alone holds this word.
* **An LLM that is late is said.** The answer blamed the data (*nothing that fits*), and the nearest index was counted without a word of the question: *failed runs* gave all the runs. Now no figure is given then, or the answer says
  that the dashboards were read instead. A word that nothing used is said: *Not limited to "failed"*; other programs find it in `notes`.

Limits: every program behind one key reads with the rights of one Superset user, and Grafana and Kibana are read with their service account unless `grafana.roles` and `osd.roles` say which roles may. The API is made for the light mode. ClickHouse is not a source yet. A limit is applied to the number fields of an index, not to a metric.

Measured (the lab, 2026-12-23): 4,327 unit tests passed, none failed, 97.4 % of the lines of the light mode and 97.3 % of the full agent's; 29 more for the MCP server. The 28 fixed questions with the LLM off: 28 right; the first
two were slow (28 s and 26 s, just after the installation; 2 s when asked again later), the others 3.2 s at most. The 10 that need the LLM, with a local model of 35 billion parameters: 10 right, 21.1 s at most. Without any route, 15
questions through `route`, 0.2 to 27 s: each to the right engine, 14 to the expected index or metric; the LLM does not always choose the same index when two fit, a route settles it. With a route that says the whole calculation: 0.3 s.
The MCP server installed from its zip in a clean environment, as INSTALL-PROCEDURE says, with a played middleware (client certificate, signed tokens) and the supagent of the lab: CPU asked of Prometheus in 0.7 s, failed jobs of
OpenSearch in 15.5 s. Not measured: a real company middleware or gateway.

## 0.16.1 — 2026-12-23

**What the first day of 0.16.0 showed.** Same tables (v23): from 0.14.x to 0.16.0, install the wheel on every host and restart. Nothing to learn again.

**The chat**

* **A figure is asked of the data first.** "CPU usage of srv-12" read dashboards. The indices (osagg) and the metrics (promagg) are now asked first; a dashboard is read when it is asked for (*analyse...*, its title,
  *how is production?*, *any problem on...*), or when the data cannot give the figure.
* **A server's CPU, memory, disk, network and load, without the LLM.** The program knows how they are calculated from the usual metrics (node_exporter, windows_exporter, telegraf): in %, of one server, of several, by region.
* **The conversation is carried on.** The subject, the period, the conditions and the names go from one question to the next: "cpu of srv-1 and srv-2", "and their memory?", "yesterday?"; "failed jobs yesterday",
  "and for RISK?", "what is the main error of them?".
* **What is counted is asked of the records**: runs, failures and orders of the index that has one document for each, before a counter of the metrics. A French word finds the value it means ("échecs": FAILED).
* **Two names in one question are both read** (only the first one was), also when the servers are written with a domain and a port (`instance`). A name that nothing holds is said, no more the figures of everybody under it. No data is said as no data.
* A figure limited to one server always says which one.

**The map**

* **A name is changed** (*Its name here*): the data keep theirs, both find it. **A thing, a kind, any link is deleted**; the next learning does not bring it back. *Belongs to* works, one **Save** for the whole form,
  and a thing that does not exist yet is added with its link. **+ Add** is at the top of every page of the map.
* **Names to confirm: one list, all kinds together.** Narrowed by a word, a kind, a label or a field; ticked one by one or all that the filters show (5,000 at once at most); confirmed, moved to another kind or deleted in one
  save, with one *Undo*.
* **The learning follows the corrections.** Two names moved to the same kind, nothing against: the others written like them follow, marked *likely*, and it is said: ten at most. More: it asks, yes or no.
* **Nobody waits for the map**: it is made behind the page after a restart, a learning or a change; a thing opens before its links are read; the documentation is written once.

**The settings**

* **Choose the dashboards.** The list of Superset, Grafana and Kibana with a switch on each dashboard and each panel. A dashboard switched off leaves the chat at once; a panel switched off, or anything switched on, counts a few seconds later. New: `light.superset_new`.
* *What waits for review* belongs to the full agent: it is no more on the page of the light mode, *Names to confirm (n)* and *Choose the dashboards* are.

Limits: a server's figures need the metrics' usual names; under other names, describe the metric in the *Catalog*. What a whole label holds is not guessed from your corrections. Two things are not merged into one.
*Any problem on X?* still reads the dashboards.

Measured (the lab, 2026-12-23): 4,226 unit tests passed, none failed, 97.3 % of the lines of the light mode and 97.3 % of the full agent's. The 28 fixed questions with the LLM off: 28 right, 5.4 s at most; the
10 that need the LLM, with a local model of 35 billion parameters: 10 right, one call each, 17.3 s at most. Conversations of six questions on the chat page: right, 0.7 to 3.2 s for each question after the first. On a made-up
platform of 68,000 names and 3,000 servers: the list of names 0.07 s, about 3,000 names confirmed in one save 1.6 s. Not measured: a real windows_exporter or telegraf (their formulas are played in the tests only).

## 0.16.0 — 2026-12-23

**The map is changed by hand.** Same tables (v23): from 0.14.x or 0.15.0, install the wheel on every host and restart. For who may write the knowledge (AI Editor, AI Admin); the others see the result.

* **✎ Edit on every box, + Add under the map.** What a thing is (*srv-7 is a component, not a server*, or *yes, a server*), its description, its own fields (Site, On call...), its other names, its links with
  their explanation, a link that is wrong taken away. Names the data do not show are added. A kind is renamed, moved, hidden, always drawn, or made new (*Sites*).
* **Many at once.** *Select* in the list of a kind, then say what they are; *n to confirm* shows alone the names the data do not prove (they were past the end of a long list); or all those written alike (`*_proxy_*`), those to come included; or all that one label or one field holds (*instance* in this
  index is containers).
* **Metrics to check, only when set.** On one thing or on each thing of a kind: a metric, or an index with a condition. They are read for that thing alone when it is opened, against their usual, and
  the chat gives them with *any problem on it?*. None set: nothing is read.
* **By hand wins, and is seen.** Everything said by hand is marked ✎ with who, when and why, here, in the chat, in the documentation and for the other programs (MCP). The learning never undoes it. When you say
  what one name is, the form offers *the others written the same way*, with a few of them, unticked.
* **Undone in one click.** *Undo* after each save; *Changed by hand...* lists all that holds, with *Take back* on each, and the history, to go back to any moment.
* The chat, the search and the documentation know a thing by its other names, and use the names given to the kinds.
* Short names (n3, n4) are recognised by those of the inventory written the same way (n1, n2): the figure was compared as if it were a letter.
* A list of hosts (an inventory's file) is no more quoted on the page of a server as if it described it: the card says in which inventory, in which groups.
* Two links of the map that end at the same place no more write one word over the other. A thing that is not on the map says so, no more an error.

Limits: one team changes one map; what two people save at the same moment on the same thing is refused to the second one, who is told; *Undo* never takes back what somebody else saved since. A metric to check of a database that the reader may not query is neither read nor named.
Another name that is also an ordinary word of your questions ("production") would be read as that thing everywhere: the answer ends with the names it changed.

Measured (the lab, 2026-12-23): 4,157 unit tests passed, none failed, 97.5 % of the lines of the light mode and 97.3 % of the full agent's. The 28 fixed questions with the LLM off: 28 right, 3.1 s at most; the
10 that need the LLM, with a local model of 35 billion parameters: 10 right, one call each, 17.1 s at most. Every form was used in a browser, and the pages were looked at in the size of a phone too; back to 0.15.1 with changes made: its map is the one of the data, and they are there again with 0.16.0.

## 0.15.1 — 2026-12-23

* **A metric with many series is read.** Asked by its name, or by the LLM's form, a metric with more series than the learning lists (`learn.series_sample`, 1,000: on a large platform, most of those
  given by server) answered "not read: invalid literal for int() with base 10: '>=200'". Since 0.14.0. Same tables, nothing to learn again: install the wheel and restart.
* Shown without saying by what, such a metric is split by a label that says who it is (region, application), no more by `cpu` 0, 1, 2. "By mode" gives each mode of a CPU, no more the free time alone.
* A metric that could not be read is said by its name, no more by its number in the dictionary (#565).

## 0.15.0 — 2026-12-23

**Questions to the data themselves.** Same tables (v23): from 0.14.x, install the wheel on every host and restart.

* **What no dashboard shows is asked of the indices (osagg) and the metrics (promagg).** "Which server had the most failed runs last week?", "average amount per desk",
  "in prometheus, what share of the jobs failed per application in PROD?". The program finds the sources by their names, fields, values, descriptions and the panels that use them; the LLM
  fills in one small form (source, calculation, field, conditions); the form is checked against what the source holds and against the team's definitions, with one correction; the program writes the SQL or the
  PromQL. The LLM never writes a query. The definitions of the *Catalog* (rules, guides, formulas) go with the sources.
* **Explained before it runs.** osagg says what the query will do; one that would bring documents back one by one is not run. The explanation is in the answer's *Details*.
* **Compared like the panels**: with the same period of the 4 weeks before, or of the days before.
* **The answer is written by the program**: who comes first, the table (value, usual, peak), what is unusual, and the exact thing read. The same for a metric or a field asked by its name: the LLM
  had written a wrong sentence there ("1 more order"). It writes only when a reason or an analysis is asked.
* **Follow-ups without the LLM**: "and the week before?", "only for X", "and yesterday?". "Why?" gives the same records by the field of their index that says a cause (error category, reason).
* **The dashboards leave a precise question to the data** when they only come near it, or cannot be limited to what is asked (a panel without environment, asked for PROD).
* **Twice the figures**: when the LLM read one more source "for 23/09 to 24/09", its own way to write "yesterday", two whole days were read under an answer about one. The dates of the question written
  back are that same period.
* **Dates without hours are read by whole days.** On an index or a table with a business date, "last 24 hours" held today's part of the day alone and was compared with whole days: at 14:00,
  everything looked far too low. It is now the last whole day (as many as asked: "last 7 days"), said under the answer; "today" is read and not compared, its day is not over. The same on the
  panels of Kibana and the charts of Superset. A load that comes the day after is its last day, no more "no data".
* **None is a zero**: "how many failed?" on a day without any is 0 against its usual, no more "no data".
* A metric that has lost a label is said so in words, no more with the database's error.

Limits: one source for each form, two forms for a question at most; no question that joins two sources. A source is found when its name, its fields, its values or its description have the words of the
question: describe it in the *Catalog* when it is not. The nearest field can be taken when the index has no field for what is asked: the line above the table says which one.

Measured (the lab, 2026-12-23): 4,115 unit tests passed, none failed (the store tests on PostgreSQL included), 97.5 % of the lines of the light mode and 97.3 % of the full agent's. The 28 fixed questions with the
LLM off: 28 right, 12.1 s at most after a restart; the 10 that need the LLM, with a local model of 35 billion parameters: 10 right, one call each, 10 to 26 s. New questions to the data, same model: 7 to 23 s, one call, two when a
rule of the team was left out; their follow-ups 1 to 2 s, none. Six of these answers compared with queries written by hand: the same figures. Not measured: another LLM, and an osagg older than 0.2.15 (played in the tests only).

## 0.14.4 — 2026-12-23

**What the first day on a real platform showed. Same tables (v23): from 0.14.x, install the wheel on every host, restart, then *Learn now* once** (this first
one is longer: it reads the whole repositories).

* **The documents and the git repositories are read by the learning.** "One page per address" (0.13.0) is a rule for wikis: it also cut a repository to
  its README, so no inventory was ever seen. A repository is now read whole, up to `docs.repo_files` (1,000), its README and its Ansible inventories first; one already
  cut is read again by itself. *Learn now* has a step for them, with the files read, the servers found in the inventories and, for a document not read, the reason.
* **What a name is: server, application, component, container.** The label that holds a name does not say it: `instance` holds servers, and also identifiers, containers
  and applications. Each name is now judged on proofs that do not depend on each other: git (inventories, compose files, Kubernetes, roles), the documents
  (the word beside the name, the heading of its column in a table), the labels and fields that hold it, and the way it is written compared with the names already proved.
  Two proofs that agree: sure. One: likely. Proofs that disagree: to confirm, with the reason. No list of names and no company's rule in the code, no LLM. Identifiers
  (UUID, hashes) are no names any more; `name (server.domain)` is the server; `server_something` is a container on that server. A server shows its groups of the inventory.
* **A name is asked of the data themselves.** A server that no dashboard and no list of names holds is looked for in the metrics (promagg) and in the indices
  (osagg), in 4 seconds at most, before anything is said of it. Unknown everywhere: said so, with the nearest names, without the LLM. A source that did not answer is said.
* **Weird answers.** A server's name was cut in two and answered with another one's documents; an unknown name was read by its parts (`srv-amer-999` answered with the
  regions, for its "amer"); the word "new" of a sentence was taken for the status NEW; the answer repeated a heading of the prompt ("not listed in the TEAM PAGES").
* **"How do you get the usual number?"** is answered by the code, with the rule, the dates compared and the panels compared, in English and in French. A sentence after an
  answer is about that answer, no more a search for metrics with these words.
* **15 seconds before each answer when the Celery worker was busy**: 1.5 second in the light mode.
* **A Superset dashboard without a record in the period.** The chart's own time column is tried when the dataset's main one has nothing; dates are read however
  the database writes them. Asked by its name, a dashboard with nothing recent gives its last records, or its own period, said so and not compared. The reason names the
  time column and the last record. The same question on nine charts of one dataset is asked once.
* **The first question of an hour, twice as fast.** To know since when a Prometheus metric has data, its first and last sample of five weeks were read: 27 to 52 seconds
  per metric on the lab, and every panel waited. Prometheus is now asked if it has a sample at the end of the period and at the start of each usual one (milliseconds). A dataset
  with row-level rules, or made of a query, is still asked by SQL, as the person who asks. Cold, on the lab: one server 22 s -> 11 s, "How is production?" 27 s -> 14 s, a
  server without data 33 s -> 3 s, and no more panels "not read within 30 seconds".
* **A server that no panel has a figure of** is answered with what git and the documents say of it: its groups in the inventory, the documents that name it.
* `superset supagent ask` failed in the light mode.

(0.14.3, given to one platform on the same day and not published, is this version without two things: it called a count "new, usually 0" on a metric younger than two days,
and said nothing of the inventory for a server without figures.)

Limits: the inventories are read from Bitbucket repositories (an address of GitHub or GitLab is read as one web page). A name that is both unusual and held by one label
only stays "to confirm" until git, a document or another source speaks of it.

Measured (the lab, 2026-12-23): 4,055 unit tests passed, none failed (the store tests on PostgreSQL included), 97.4 % of the lines of the light mode and 97.3 % of the full agent's.
The 28 fixed questions with the LLM off: 28 right, 4 to 12 s at most after a restart, 1.2 s warm. 8 different questions with a local model of 35 billion parameters: 8 right, one call each, 6 to 21 s (before the last change of
speed; after it, three asked again: right, 12 to 33 s cold). A repository of 1,000 files read in 1.2 s from a server on the same machine; 65,000 names sorted in 0.9 s; an exact name looked for in the metrics and the indices in 0.5 s
(2.5 s the first time). Not measured: a real Bitbucket, and a platform with containers and identifiers among its servers (played in the tests only).

## 0.14.2 — 2026-12-23

**Grafana panels on OpenSearch and Elasticsearch are computed. Same tables (v23), same settings: from 0.14.x, install and restart; then "Refresh the
dashboards" once, so that these panels are read.** The versions 0.13.0 to 0.14.1 were not published: what they brought is in this one.

Both modes:

* **Grafana panels on an OpenSearch or Elasticsearch datasource** were named as not read. They are now computed like a Kibana panel: count, average, sum,
  minimum, maximum, unique count, percentiles, extended statistics, rate, ratio of two measures (an error rate), logs and raw documents (their
  number), by terms or by filters, with the usual value, the colours and the thresholds of the panel. Grafana says how the panel is computed; the
  figures are read through Superset's own OpenSearch database, **with the rights of the person who asks**. Said as not computed, with the reason: PPL, ES|QL
  and DSL queries, traces, value scripts, derivatives, nested fields, a calculation on each step of time.
* **What the LLM wanted to read and did not get is said**: when it asks for one more dashboard and that reading is not finished in its 10 seconds, the
  answer comes with "Also wanted for this answer, not read: ..." and the reason. Proven on a Grafana made slow on purpose (25 s for each query): the answer came in
  11 to 12 s.
* A panel that could not be read is said under the answer with its reason, no more as a point of the LLM's list without a figure too.
* **A source that does not answer in time is said so**; the reason shown was "ExceptionGroup: unhandled errors in a TaskGroup".
* **An LLM server that refuses two fields of a request** (not one) made the first question fail: each refused field is left out in turn.

The full agent (light mode off):

* **Learning**: the usual values are saved table by table: one table that failed took back those read before it. A drafted alert whose value is not a number was
  lost. The names of old PostgreSQL encodings (KOI8R, WIN125x) are known.
* **Two fields that go together** (an application and its component, a component and its server) are read for every pair: with three such fields or
  more, one pair could be read twice and another never.
* **`learn.agent_catalog` off is obeyed**, and two passes of the agent's own catalog no longer run at once: a function hidden by another of the same name was
  never called.
* Functions that nothing used are removed.

Measured (the lab, 2026-12-23, on this version): 4,002 unit tests passed, none failed, none skipped (with the knowledge store on a real PostgreSQL);
they run 97.3 % of the lines of the whole package, 97.6 % of the light mode's and 97.3 % of the rest (92.3 % of the branches). Browser tests: 5 of the
light mode passed; 25 of the full agent passed and 9 were skipped (5 of them the light mode's own), just before the last change (the LLM's points on
panels not read). The 28 fixed questions with the LLM off: 28 right, 17.3 s at most after a restart, 2.6 s warm, 0.3 s in the middle. 10 questions
with a local model of 35 billion parameters, just before that change too: 10 right, one call at most, 8.5 s in the middle, 15.6 s at most. A Grafana
dashboard of 13 forms of panels on OpenSearch: 11 computed, equal to Grafana's own answers except one average that Grafana makes from a part of the
documents (ours reads them all). Installed from the wheel on a copy of a 0.12.2 database: `init` 24 s, first learning 50 s. On a test platform
upgraded with it: the first question of a clock hour took 35 s to its figures and said it was partial; the same one a minute later, 0.9 s.

Not measured: a real source of 100,000 names; the 162-question suite of the full agent on this version.

## 0.14.1 — 2026-12-23 (not published)

**Install this one instead of 0.14.0: same tables (v23), same settings. What its tests found when they were brought to every part of the package.**

Both modes:

* **An answer is no longer lost** when the step after it ("remember that ...") fails: the answer was written, then taken back with the error of that step.
* **The analysis is not held by what the LLM adds to it** (light mode): when it reads one more dashboard by itself, that reading has 10 s, no more the
  30 s of the question's own figures (one analysis took 50 s); what is not read by then is said.
* **A panel is called slow only when it is**: with `light.read_seconds` under 28, a panel not read in time was left out of the answers for an hour as
  one that "takes more than 28 seconds".
* A wrong page number, size, source or version in an address of the pages gives the first page, no more a server error.
* A SQL syntax error is written without the terminal's colour codes.

The full agent (light mode off):

* **A dead LLM server no longer holds the learning**: each step waited for it with its retries, 20 minutes in all, and its silence was kept for a week as
  what the server can do. It is tried once in a few seconds, said, and the learning goes on.
* **More links read, and right**: a service named without its port in a workload's environment (`DB_HOST: orders-db`) is a link; "the gateway, not the
  checkout, calls the catalogue" is the gateway's link (it was read as the gateway calling nobody); a queue or a database of a drawing calls no one;
  "v1", "avro" or "public" in a Schema column is no other name of a topic.
* **A replica asked by its name but never learned** is read with the fields of the same table in the main database: they were not given, so the
  question had no field to filter on.
* **Sizes**: a query that converts bytes divided by a rounded number (1.04858e+06 for 1,048,576).
* **A page with no text** (one that a browser builds with scripts) is said so; it was marked "ok" with nothing read.
* A chart refused for one reason gives this reason to the LLM; it was given an empty one.

Measured (the lab, 2026-12-23, on this version): 3,660 unit tests passed, none failed, none skipped; they run 95.06 % of the lines of the whole package,
97.5 % of the light mode's and 94.8 % of the rest (89.3 % of the branches). Browser tests: 5 of the light mode; 25 of the full agent passed and 9 were skipped,
just before the two changes of the light mode's reading times. The 28 fixed questions with the LLM off: 28 right, 17.1 s at most after a restart, 2.9 s warm; in an earlier run,
the first reading of an hour, 26 were right and the longest took 30.9 s: one came incomplete and said so ("At least 3 of 15 panels need attention (10 not compared in
time)"), one gave 6.03 where 5.85 was expected (3.1 % off, 3 % allowed) with a panel still being read. 10 questions with a local
model of 35 billion parameters: 10 right, one call each, 7.6 s in the middle, 15.5 s at most. Installed from the wheel on a copy of a 0.12.2 database: `init` 25 s,
first learning 50 s.

Not measured: a real source of 100,000 names; the 162-question suite of the full agent on this version. Not read: Grafana panels on OpenSearch or Elasticsearch
datasources (they are named as not read).

## 0.14.0 — 2026-12-23

**The Map: what is watched and how it is connected, one thing at a time; the same answers in the chat, in the documentation and for other
programs. No LLM call in any of them.**

* **The Map page** (new tab beside Chat) draws the *kinds* of things, never their thousands of values: servers, applications, pools, teams...
  A kind is found in what the dashboards split and filter by, and in what several sources share; `NODE`, `node`, `instance` (with its port)
  and `SERVER` are one kind when they hold the same values, and stay apart when they do not. About ten boxes for any size of system
  (`map.kinds`; `map.show` and `map.hide` for the ones to add or leave out), with what is unusual in the last 24 hours on top.
* **One thing**: a search box, then a server, an application, a metric, an index or a dashboard with what it is linked to at that moment, as
  shares ("used by applications: A 31 %, B 14 %"), or "all of them: shared" when a link says nothing; its state, the panels that show it, the
  passage of the team's pages that names it, and where each figure was read. The links are read from the data when they are looked at, with
  the rights of who looks: nothing is drawn by hand, stored or reviewed. "Nothing unusual" is only said once every production panel was read.
* **Links in the chat**: "what runs on srv-3?", "which applications use POOL_03?", "who owns PAYMENTS?", "what does job PRICE wait for?", in
  English and French, for a thing named in the question, answered from the map without the LLM. A question that asks a figure still goes to the dashboards.
* **The documentation is written when it is opened** (Map → Documentation; Word, PDF, Markdown): the kinds, the dashboards panel by panel with
  what they show and from which level they alert, the indices, the metrics. In the light mode nothing is built at night, stored, reviewed or
  out of date. The full agent keeps its Context.
* **For other programs**: in the light mode `superset supagent mcp` serves six tools that only read (`system_map`, `find`, `describe`,
  `how_linked`, `read`, `production_status`), about 400 tokens of definitions and 700 per answer at most, with the rights of the user
  `mcp.user`. `--tools all`: the full agent's tools, as before.
* **Changed**: this server no longer listens beyond the machine without a token (`mcp.token`, sent as `Authorization: Bearer ...`), unless
  started with `--behind-gateway`.
* **Every name of a big platform**: a label or a field with more than 1,000 names kept a sample or nothing, so neither the map nor the chat knew
  the servers of a platform of 5,000. The learning now reads all the names of servers, pods, applications... once per label (50,000 at most) or
  field (10,000 at most, the most frequent ones); "free space on srv-4242" works. Tables v23: `supagent_names`.
* **Fixed**: with `agent.now` set (a copy of data that ended in the past), the learning read the metrics at the clock's now and found nothing.
* **Fixed**: the names of the metrics a panel uses held pieces of functions (`su` for `sum`, `increas` for `increase`).

**Every day: what is wrong, since when, how sure**

* **Production at a glance**: the empty chat shows the state of the production dashboards before anything is asked, each unusual line a question
  to click, refreshed every two minutes (`GET /supagent/api/now`).
* **The next question** under the last answer: why, yesterday, since Monday, what it is linked to; the choices when a name fits several things.
  A question that names nothing ("and yesterday?", "why?") keeps the subject of the one before.
* **Moments as people say them**, in English and French: "at 04:15", "around 9:30", "2 hours ago", "since this morning", "since Monday 14:00",
  "this weekend", "hier soir", "depuis minuit".
* **How sure**: every kind, name and link says *sure*, *likely* or *to confirm*, with the reason (the same values in two sources, the words of a page,
  a name only). A name alone never makes a link sure.
* **Better than usual** is said apart from worse than usual, and never counted as a problem.
* **"All normal" is not said of what was not read**: when most panels could not be read, the answer begins with how many. The glance, the map, the
  daily report and the MCP service count them the same way.
* **A panel is counted once**, though the LLM reads it again or for another period; a count of events is a whole number.
* **Reasons in words** ("its data orders is not in the database (any more)", "its server refuses the access"), in French too.

**Reliable at size**

* **Is it ready?** `superset supagent check`, or *Check everything* in the settings: every source asked, one panel of each system computed, the LLM's
  answer, the workers, the clock: what works, what is missing, what to do.
* **Slow panels no longer hold the answer**: once three quarters are read the others get at least 10 s more, then are read behind, and the answer says
  which. A panel known to be slow within the hour is set apart, and still read when it is asked for alone.
* **The past is read once an hour**: the usual values of a panel are kept for the hour, so the second question about it is fast.
* **The light learning** learns the labels and fields of what the dashboards show, and the others by their name: `learn` prints what it did in words
  (`--json` for everything) and says at each step where it is.
* **The commands say what is wrong in one line**: no store, no service user, a wrong catalog gave a stack of code. `import-catalog` names the sections of
  a file that no one reads: a rule written there was lost without a word.
* **Fixed**: after `init --viewer-data all`, a later `init` printed that no data was given to the viewers, though they still read every database. It
  now says so, and how to take it back.
* **Fixed**: a SQL query was read as PromQL when the dictionary could not be read (`SELECT` and `FROM` taken for tables).
* On a phone the conversations fold behind a button.

Measured (the lab, 2026-12-23, on this version): 3,244 unit tests passed, none failed; they run 89.1 % of the lines of the whole package, 96.8 % of the
light mode's and 88.2 % of the rest. Browser tests: 5 of the light mode, 25 of the full agent. The 28 fixed questions with the LLM off: 28 right, 0.3 s
in the middle, 2.6 s at most when the sources are warm; an hour's first reading takes up to 20 s. 10 questions with a local model of 35 billion parameters: 10 right, 15.5 s in the
middle, one call each at most. Installed from the wheel on a copy of a 0.12.2 database: `init` 29 s, first learning 47 s. On 981 dashboards of 9,808
panels and 100,000 metrics (a played platform): learned in 50 s with 397 requests. On 60,000 metrics, 400 indices, 5,000 servers and 20,000 pods (110,000
rows, a temporary database, the source's answers played): the names kept in 0.9 s, the map built in 2.4 s and 125 MB, a search in 0.01 s, one server in
0.03 s, the documentation of 300 dashboards in 0.2 s. On the lab's data one thing takes 1 to 3 s, almost all of it the sources' own time.

Not measured: a real source of 100,000 names; the 162-question suite of the full agent on this version. Not read: Grafana panels on OpenSearch or
Elasticsearch datasources (they are named as not read).

## 0.13.1 — 2026-12-23

**Install this one instead of 0.13.0: same tables, same settings, two corrections.**

* **Fixed, a wrong figure**: a metric that no dashboard shows is known by its name only; "node_load5 of srv-7" gave the average of every server without a word. Its
  labels are now read live, a server is found under the label that names it there (`instance`, with or without its port), and what a figure
  cannot be filtered or split by is written in its title. Same for a field of an index.
* **Fixed, a count too sure**: when the usual values of some panels were not read in time, the headline still gave "5 of 15 panels need attention" and called those panels
  normal; only the last lines said it. It now says "At least 5 of 15 (8 not compared in time)", and never calls normal what was not compared.

Measured (the lab, 2026-12-22): unit tests 2,685 passed, 16 skipped; the 28 fixed questions with the LLM off, on a dictionary the light mode learned alone: 27 right
(one average 3.1 % off, for 3 % allowed). Not run again on 0.13.1: the questions with the LLM (it now reads one line more when a comparison was cut) and the browser tests.

## 0.13.0 — 2026-12-23

**The light mode, on by default: dashboards and metrics only, at most two LLM calls, a daily report.**

* **The chat** finds the dashboard, panel, metric or field in a card index (100,000 names in about a second), reads the values itself, in
  parallel (Superset, Grafana through its MCP server, Kibana), compares them with the same hours of the 4 weeks before, and gives the LLM
  1,000 to 3,000 tokens to explain. The figures are shown before the LLM answers, and without it when it is down. A number the LLM writes that
  was not read is removed. `light.enabled` off brings the full agent back.
* **Lists are lists**: a list written right under a sentence, as LLMs do, was shown as one paragraph with dashes (chat and exported files).
* **A peak is not compared with an average**: the text says "usual peak" or "usual average".
* **An empty panel is not "not read"**: it is listed apart, and the list under a summary shows the server the text names.
* **Honest when slow**: a reading cut by the time limit is said ("2 of 2 panels need attention (13 not read)"), never kept for the next
  question, and finished in the background. While the chat page is open the production dashboards are read again before their ten minutes
  are over.
* **Daily reports**: asked in the chat ("send me the production status every day at 8:00") or with the Daily reports button; in their own
  conversation and by e-mail; what changed since the last one.
* **The wiki: one page**, never the pages under it (`docs.single_page`, on). A whole Confluence space is refused.
* **The learning ends**: each step in its own thread with a time limit, names written in bulk, no LLM call (`learn.essential_only`, on). Up to
  0.12.2 a database of 100,000 names went on after its time was up (one query and one commit per metric), then waited for the LLM's
  descriptions. `learn.max_objects` 20,000 -> 300,000.
* **The Settings page**: the settings that matter first, the limits folded under Advanced, the full agent's under More settings.
* **Fixed**: the summary of an answer marked Helpful that fails no longer fails again in its error handler (an undefined name).
* Tables v22: `supagent_board_card`, `supagent_report`.
* New guide: `docs/LLM-INPUT-GUIDE.md`, what to give an LLM with more than 100,000 metrics and fields.

Measured (gate G-0.13.0, the lab, 2026-12-22, a local Qwen3.6-35B-A3B): unit tests 2,667 passed, 16 skipped; browser tests: 3 of the light
mode, 29 of the full agent with the light mode off, all passed. 28 fixed questions with the LLM off: 27 right, both with nothing in the caches
(30 s at most) and with warm caches (0.2 s in the middle, 2 s at most); the other one gives an average 3.1 % from the reference for a limit of
3 %. 10 of them with the LLM: 10 right, one call each at most, 12 s in the middle, 17 s at most.

Not measured: the 162-question suite of the full agent. Its prompts and tools are unchanged; the code that runs an answer and the learning
are not.

## 0.12.2 — 2026-12-05

**The two agent settings measured in 0.12.1 keep the LLM server's prompt cache; measured again, still off.**

* **`agent.task_contexts` (off)**: the question goes into every call of an answer exactly as it was asked, and the work
  plan (one line per finished task) comes last, after the current task's messages. In 0.12.1 the plan was written into
  the question at every update, so the server read the whole request again each time.
* **`agent.task_tools` (off, needs `agent.task_contexts`)**: every call offers the same tools; the plan at the end names
  the ones to use first for the task in progress. In 0.12.1 the tool list changed with each task, which cost the server
  its whole cache. The last calls of an answer (where it must write) carry no such line and the same tool list.
* With both settings off, every request is the same as 0.12.1's.
* Measured on the main suite with a local 64k model: the cache loss of 0.12.1 is gone (re-read prompt tokens per answer
  as with the settings off, where 0.12.1 doubled them), but there is no gain either: answers not more right and LLM
  seconds per answer up 8 to 10 %. Keep them off.

Measured (gate G-0.12.2, the lab, 2026-12-04/05, the LLM a local Qwen3.6-35B-A3B on a 64k context): unit tests 2,581
passed, 45 skipped; the new tests fail on 0.12.1 (14; 4 others are regression guards); the knowledge store's tests 16
passed on both extension pairs; the main suite (162 questions): settings off 152/162 right, wrong-silent 8, re-read
prompt tokens per answer 7,744, LLM seconds per answer 144; agent.task_contexts on 150/162, wrong-silent 9, 2 errors,
re-read 7,449 (-4 %), 155 s (+8 %); agent.task_contexts + task_tools on 149/162, wrong-silent 10, re-read 7,972 (+3
%), 158 s (+10 %).

## 0.12.1 — 2026-12-02

**An unreachable LLM costs seconds; one meaning of "admin"; two agent settings to measure, off.**

* **The LLM is probed before a draft of the overview or a sort of To review** (`llm.probe_seconds`, 5): an unreachable
  server answers in seconds and the rules go on alone ("not reachable (probe)"), where 0.12.0 waited for the LLM
  client's retries (13 minutes in the lab).
* **One rule for admin**, for the pages and for the overview given to the agent: Superset's configured admin role
  (`AUTH_ROLE_ADMIN`), or a role holding the AI admin permission, given directly or through a group. A site whose admin
  role is renamed, or given through groups, keeps the admin pages; the AI Admin role counts through its permission.
* **`agent.task_contexts` and `agent.task_tools` (both off)**: a big request's calls carrying the question, its work
  plan and the current task's messages only, and a task's tools by its kind. Measured on the main suite with a local
  64k model they did not pay: answers as right (136 vs 138 of 144, wrong-silent 4 vs 5), but 10 % more prompt tokens,
  11 % more calls, and the longest investigation slower and in error (the plan written into the question changes the
  start of every request, so the server's prompt cache is lost). Keep them off; 0.12.2 changes how the plan is given.
* **`agent.overview_block` (off) measured**: with the overview given to an admin's questions, 140 of 144 right and 3
  wrong-silent against 138 and 5 without it. Turning it on is the admins' choice.

Measured (gate G-0.12.1, the lab, 2026-12-01/02, the LLM a local Qwen3.6-35B-A3B on a 64k context): unit tests 2,568
passed, 45 skipped; the new tests fail on 0.12.0 (32; 7 others are regression guards); the knowledge store's tests 16
passed on both extension pairs; the main suite (162 questions, 144 without the metrics questions, whose Mimir was down
for R0 and R1): settings off 138/144 right, wrong-silent 5; agent.task_contexts + task_tools on 136/144, wrong-silent
4, prompt tokens per answer +10 %, calls +11 %, 4 errors; agent.overview_block on 140/144, wrong-silent 3. The metrics
questions again with Mimir up: 10/14, 10/14 and 12/14.

## 0.12.0 — 2026-11-30

**Describe your system once, and To review is sorted for you.** An admin gets an overview of the system drafted by
the AI from what supagent already learned, corrects it and saves it; the links, values and tags waiting in To review
are then sorted against it in groups, decided with one click each. Nothing reaches the map without an admin's click.

The overview (*Data dictionary → Knowledge → Overview*, admins only)
* **Draft my overview**: the projects (the approved applications), what each does (the values' descriptions; the AI
  writes the missing ones, `overview.max_llm_calls` at most), their approved parts, their repositories and wiki
  spaces (what the documents' understanding says they belong to), the links between projects. Waiting parts are
  only *suggested*: ticking one lists it under the project, never approves it on the map.
* **Save** makes it yours: never written over; **Draft again** shows a newer draft beside it. It is in the knowledge
  backup; restoring a backup made before 0.12.0 leaves it as it is. It is never in the search and never shown to
  other users.

To review, sorted by your overview (admins)
* The waiting links, values and tags (tags of approved values) go in three piles: **Fits** (both ends inside one
  project, or a link your overview states), **Contradicts** (two projects you said do not interact), **Can't tell**.
  The items of one kind and origin are one **group** ("NODE of jobs with APPLICATION: part of"), with its reason, its
  count and examples; the groups the agent's answers used most come first.
* **Approve group** approves the group's links and their waiting end values (nothing else: not the parts and tags a
  single value's approval brings); **Reject group** rejects its links, or its values with what goes with them; each
  asks once with the exact counts and acts on that pile only. **Open** shows the cards; **The list** is To review as
  before. Without a saved overview, To review is exactly as in 0.11.9.
* The sort runs after each classification and learning run, when the overview is saved, and with **Sort again**; the
  rules decide first, then the AI once per group the rules leave (`triage.max_llm_calls` at most), which only orders
  what waits. Items proposed since the last sort are said ("not sorted yet"). A restore of the categories drops the
  sort (it is made again).

The agent
* `agent.overview_block` (off): the saved overview given with an admin's question (`agent.overview_chars`); to be
  measured in 0.12.1 before it is proposed on.
* What the documents and the catalog state is read in a fixed order: the same names whatever the rows' order.

Measured (gate G-0.12.0, the lab, 2026-11-30): unit tests 2,529 passed, 45 skipped; the new tests fail on 0.11.9 (60;
8 others pin today's single-card behaviour); the knowledge store's tests 16 passed on both extension pairs; the six
learning development sets the same as 0.11.9 (mean share 0.9585); browser tests 28 passed with writes. On a copy of a
lab database upgraded from 0.11.9, its LLM unreachable: an overview of 14 projects drafted and saved; 2,026 waiting
items sorted into 9 groups (the largest 1,990 items, one click), every item with its row, no value, link or tag
changed by the draft, the save or the sort; the rules' part of the sort 12.8 s. Not measured: the AI's verdicts (the
lab's LLM was unreachable); with it unreachable, the one failed call waited 13 minutes for the client's retries.

## 0.11.9 — 2026-11-29

**One refused text no longer stops every embedding; a document is read by one process at a time; the hourly reading
no longer loads every web document's text; what the documents state is proposed the same whatever the rows' order.**
Four faults found in a review of 0.11.8.3, each reproduced by a test before it was fixed.

The embeddings
* **A text the embedding server refuses is skipped, the others get their vectors.** A batch refused for one of its
  texts (HTTP 400, 413 or 422: too long for the model, for instance) stopped the step; the next pass sent the same
  batch first, so every piece older than it waited for good (found by its words only). A refused batch is now sent
  again one text at a time; the text refused alone is skipped for that model (logged) and tried again when its text
  or the model changes. An outage (no answer, 401, 403, 429, 5xx) skips nothing: the pieces are tried at the next pass,
  as before. A server that refuses every text (a wrong `embed.model` name) skips them all: correct the setting and
  they are tried under the new name. The knowledge check no longer counts skipped pieces as missing vectors.

Reading the documents
* **A document is read by one process at a time.** Its claim was not checked: a Read again, a second click or a saved
  change during a reading (hours for a big wiki) started a second full reading beside the first, both writing the
  same document. The claim is now one conditional update: a document being read is not read again.
* **Read again during a reading says so and starts nothing** ("this document is being read now: that reading reads
  its pages as they are now"), next to the button. **A saved change of the address, the sign-in or the options
  during a reading** is read as soon as that reading ends (the document is due at the next hourly tick if the
  reading ended meanwhile); the page says so. A reading whose process died is taken back after 6 hours, as the
  hourly tick already did.
* **The hourly tick no longer loads every web document's text** to see which are due, and a reading no longer loads
  the other documents' texts to see which pages they already read (only their page addresses): a few wikis of tens of
  MB each were held in memory every hour. A document's Delete also removes its marks (pieces made, reading asked).

The proposals
* **The same facts give the same proposals.** What the documents state was read with no order, and kept the last of
  some facts (a part running on a host): two copies of one database could propose a different link (one in 40,845
  in a lab run of 0.11.8.3's gate). The facts, the documents' diagrams and the data's objects are now read in a
  fixed order.

Measured (gate G-0.11.9, the lab, 2026-11-29): each fault reproduced by a test that fails on 0.11.8.3 (26 tests, all
failing there; three of them only as regression guards) and passes on 0.11.9; unit tests 2,461 passed, 43 skipped; the
knowledge store's tests 16 passed on PostgreSQL 18.6 with pgvector 0.8.6 + pg_textsearch 1.4.0 and with 0.8.1 + 0.5.0;
the six learning development sets the same as 0.11.8.3 (mean share 0.9585); browser tests 26 passed on a copy upgraded
from 0.10.9 (Read again on a document being read checked in the page). Not measured: the order fix on a big wiki (the
lab's 8,390-page test database is gone): it is measured by a test that reads the facts in two orders.

## 0.11.8.3 — 2026-10-23

**A document read is in the search at once; a learning no longer holds the search's pieces back for hours; a wiki's
Delete and Remove no longer wait.** The owner's reports of 22 October: an 8,390-page wiki (56 MB) read at 19:27 was
still "not yet" in the search at 23:00, its learning's step "search index and embeddings" running with nothing shown;
and a wiki with 2,000 removed pages and 3,000 active that could not be deleted.

The search and the embeddings
* **A document read is written into the search first.** A reading's pass understood every page, proposed what they
  state, and only then wrote the search's pieces: a big wiki waited for all of it (the understanding of every page
  again whenever the names known changed, which each learning adding metrics does; with the LLM's reading of the pages
  on, up to 200 pages of LLM calls). The pieces of every document read since its pieces were made are now written
  before the understanding, and found by their words at once; their vectors follow.
* **The understanding has its share of the pass's time.** Half of the reading's time at most (5 minutes at least): the
  pages left are read by the next pass, which goes on where this one stopped (each page keeps the names it was read
  with). Its step says how far it is ("what the documents state: 2,400 of 9,107 units"), and an admin's Stop is seen
  while it runs.
* **Embeddings go on until the pass's time is up.** A pass embedded `embed.per_run` pieces (2,000) and stopped: a wiki of
  43,000 pieces needed 22 hourly passes. Now it embeds round after round (`embed.per_run` a round) until its time
  (`embed.max_minutes`, or the learning step's) is up.
* **A flush no longer walks the whole session.** SQLAlchemy-Utils, which Superset imports, walked every object of the
  session after each flush for its aggregated attributes; neither Superset nor supagent declares one. A learning that
  proposes what a big wiki states flushed once per link proposed: the walk is skipped while no aggregated attribute is
  declared (and made as before as soon as one is). This changes every flush of the process, not only supagent's.

Deleting and removing
* **A document's Delete and a page's Remove no longer wait for the understanding.** The understanding held a whole
  document's units in one transaction until the document was understood; its Delete waited for it (14 s for a test
  wiki of 3,001 pages in the lab; with the LLM's reading on, as long as up to 200 questions to the LLM take), the
  browser gave up first, and the list said nothing.
  Reproduced on a test copy; not confirmed in the owner's installation. The units are now committed every 200 and
  before each question to the LLM; a document deleted meanwhile is left (its run goes on with the others, no error),
  a page removed meanwhile is skipped. A Delete or a Remove still blocked by the database 15 s answers what happened
  (nothing deleted, try again in a minute); the list shows "Deleting…" and why a Delete did not go through.
* **A removed wiki page with more than 200 links is still followed.** 0.11.8.2 kept at most 200 links of a removed page
  and never fetched it again, so a removed hub page lost the pages behind its later links (0.11.8.2's notes said the
  pages read stay the same: not for such a page). A page's links are now kept once each, with whether more than 200
  were left out; such a page is fetched at every reading, as before 0.11.8.2. Removals kept by 0.11.8.2 are fetched
  once more and kept again. The list of a document's pages no longer sends the links its removals keep.

Gate G-0.11.8.3 met under one amendment, written before the results of its runs were read (one of its conditions, that
two runs print the same query plan, could never hold and was replaced after its first check by a stricter one: the
same sequence of rows read): the lab's PostgreSQL text search extension (pg_textsearch 0.5.0) crashed while two copies
of the test database were open at once, because it keeps its in-memory index state by index, not by database (the
search clauses ran again, each copy with its own index); and one clause had compared rows the database returned in
another order (compared again in one order). On a generated test wiki of 8,390 pages (43,329 search pieces), the LLM's
reading of the pages on (a stand-in answering in 5 s a page), a 30-minute pass: 0.11.8.2 found a page of it by its
words 1,571 s after the pass started and embedded 2,000 of its pieces; 0.11.8.3 found it after 31 s (all its pieces
written in 59 s, before the understanding) and embedded all 43,329 in the same pass, which ended at 1,991 s; the rules
read every page, and the LLM's questions went on at the next pass where they had stopped. Without the LLM, a pass
gives the same units, facts and values as 0.11.8.2, and its proposals the same links when the database returns the
rows in the same order (0.11.8.2 itself changes one link in 40,845 with the order of the rows on disk; a fixed order
is for 0.11.9). During the understanding of a 3,001-page test wiki, a Delete answered in 0.5 to 1.1 s and a Remove of
500 pages in 0.6 s, the understanding's longest row lock lasting 1.2 s (in earlier lab runs on that wiki, 0.11.8.2's
Delete waited for the understanding, its row locks lasting up to 126 s); held 40 s by another transaction, they
answered 409 after 15 s, nothing deleted. The 5,001-page wiki of 0.11.8.2's notes reads the same 3,001 pages, its
2,000 removed pages fetched once more (their links kept again) then never. The six learning development sets:
unchanged (mean share 0.9585). Unit tests: 2,435 passed; browser tests: 26 passed. Both reports of the owner were
reproduced on test copies, not in the owner's installation.

For operators: pg_textsearch keeps its in-memory search state by index OID, not by database (seen in the lab with
0.5.0; 1.4.0's code does the same). A copy of the Superset database on the same PostgreSQL server, made with
`CREATE DATABASE ... TEMPLATE`, shares it while both are used: give the copy its own bm25 indexes (INSTALL.txt).

Upgrade from 0.11.8.2 or 0.11.8.1: pip install the wheel on every host and restart the web servers, the workers and
beat; nothing to run (tables unchanged, v20). The first reading pass writes every document's pieces once more before
its understanding (their marks are new). If `knowledge.understand` was turned off as a workaround, turn it on again:
`superset supagent settings --set knowledge.understand=true`. INSTALL.txt, *From 0.11.8.2 to 0.11.8.3*.

## 0.11.8.2 — 2026-10-22

**A wiki with many removed pages reads faster; a deleted wiki's reading stops.** The owner's report: a wiki with
2,000 pages removed and 3,000 active, "the reading takes so much time". A Confluence page removed from a document's
pages was still fetched at every reading and only then left out, so removing pages saved no time. Now a removed page
keeps, with its removal, the pages it links to and its space: the readings after list the pages under it and follow
those links without fetching it, so the pages read stay the same (not for a page linking to more than
200 pages: see 0.11.8.3). A page removed before 0.11.8.2 is fetched once
more at the next reading, to keep its links. A link written by a page's title no longer costs a request when that
page was already met (fetched, or listed under its parent or in its space). A document deleted while it is read
stops its reading within seconds; it used to read every page for nothing and fail at the end. Deleted at the very
end, nothing is saved and no error is logged.

Gate G-0.11.8.2 met (exact clauses, no LLM). On a generated test wiki of 5,001 pages with 2,000 removed (the removal
made by 0.11.8.1), its Confluence answering in 20 ms: 0.11.8.1 read it in 218 s with 9,812 requests and fetched 1,992
of the removed pages again; 0.11.8.2 reads the same 3,001 pages, identical and in the same order, in 125 s and 5,582
requests the first time (the removed pages fetched once more, their links kept) and in 98 s and 4,340 requests after,
no removed page fetched. A Confluence answering in 150 ms would take about 11 minutes instead of 25. Deleted while it
was read, the wiki's reading stopped 10 s after the delete with no error, the delete answering in 0.06 s; nothing of
the wiki was left. The six learning development sets: unchanged. Unit tests: 2,415 passed; browser tests: 26 passed.
The failure to delete the wiki the owner reported was not reproduced in the lab (the delete answered in 0.06 s idle,
during a reading and during the learning's understanding).

Upgrade from 0.11.8.1: pip install the wheel on every host and restart the web servers (the workers and beat as
usual); nothing to run (tables unchanged, v20). INSTALL.txt, *From 0.11.8.1 to 0.11.8.2*.

## 0.11.8.1 — 2026-10-22

**A server's name with any port is a component, said by the family of metrics it ships.** Not only web01:9100 (the
owner's warning): an exporter is named and part of that exporter ("The node-exporter of web01 (port 9100)", "The
oracledb-exporter of db01 (port 9161)": node, postgres, mongodb, oracledb, mysql, redis, the blackbox exporter's own
metrics...); a service that ships its own metrics is named as itself and part of it ("loki on logs01 (port 3100): it
ships its own loki_* metrics"; cortex_* is Mimir; prometheus_*, tempo_*, grafana_*...); the instance of a blackbox
probe is the target probed, "A component on db01 (port 5432), probed by the blackbox-exporter", part of nothing. A URL
in the instance label (an HTTP probe's target, "https://shop.example/health") is an address, a component, never a
server, and its host makes no server value. What 0.11.8 wrote of a probed target ("The blackbox-exporter of db01")
and its part of the blackbox exporter are put right where no person approved them.

**The server values 0.11.8 left are moved too.** 0.11.8 moved only the values with a port it had read in the data;
one the AI's classification had filed as a server (approved, or waiting in To review) or the documents' reader had
proposed stayed a server. The next learning (Learn now, or the scheduled one) moves each of them, once, and each runs
on its host's server value (linked at once with categories.label_links, else proposed). A value a person made stays a
server, and so does a moved value a person puts back in a server category; no component of its name is made beside
it while the data still reads it (0.11.8 made one). A value still waiting in To review loses what the learning wrote
of it as a server and its metrics describe it; an approved value keeps its description (edit it if it still says
server).

Gate G-0.11.8.1 met (exact clauses, no LLM). On a copy of the lab's Prometheus metrics, with the server values earlier
versions and people leave put in first: no server value keeps a port but the two a person kept (one made by hand, one
moved and put back), and no component of their names was made; the AI's values (approved and waiting) and the
documents' moved, each on its host; 182 of 182 other addresses on their host, 179 of 179 node_* endpoints described as
the node-exporter; the lab's 6 blackbox URL targets are addresses probed by the blackbox-exporter, none a server. On a
test server with a port per exporter or service, the 8 addresses are each said by their metrics (the node, postgres,
mongodb and oracledb exporters, Loki, Mimir, the blackbox exporter, a probed target) and part of their exporter or
service, the probed target of nothing, with 0.11.8's words of it put right. The released 0.11.8 on the same copy shows
each gap. The six learning development sets: unchanged (mean share 0.9585). Unit tests: 2,410 passed; browser tests:
26 passed.

Upgrade from 0.11.8: pip install the wheel on every host and restart the web servers (the workers and beat as usual);
nothing to run (tables unchanged, v20). INSTALL.txt, *From 0.11.8 to 0.11.8.1*.

## 0.11.8 — 2026-10-22

**A server's name with its port is a component on that server.** With Prometheus or Mimir data, a server category
that reads the `instance` label filed every scrape target as a server ("web01:9100"). Now its host is the server
(web01) and the value itself a component running on it, described by the metrics it ships: "The node-exporter of
web01 (port 9100): it ships the node_* metrics" (pg_*, redis_*, mysql_*, kafka_*... the well-known exporters; for
others, the prefix of its metrics), part of the exporter's own value when the map has one (node-exporter, "node
exporter"). The values filed as servers before are moved to the components at the next learning (a value a person
made stays); the links read from a metric's series, the AI's proposals and the Context's servers list follow the
same rule. On the lab's metrics: 185 server values written with their port became 185 components on their host
(182 node-exporter, 1 postgres-exporter, 1 redis-exporter, 1 Java application), none left as a server.

**What a part is and who owns it, in more of the ways pages write it.** The reading of the pages (without the LLM)
now takes a part's kind and its team from "x is the trading application, looked after by the y crew", "x, our
billing application, is run by ...", "x (application): owned by ...", "The metering application x is maintained by
...", "x is a platform service of the y crew", "x: a module of y, run by ...", "x — the trading app — is owned by
...", "The x app is maintained by ...", "x belongs to the y squad"; from a page's properties (Confluence's Page
Properties, "Key: value" lines: "Type | Application", "Owner | Payments team"); and from a catalog page's table
("Name | Type | Owner": each row a part of the kind its Type cell says). A part so defined is known on every page
(its relations on other pages are read), and "call the Harbor crew on duty" is a team, no part called. A part's name
with no hyphen, digit or capital ("lakeview") now names the pages whose title has it as a whole piece ("Design:
lakeview (53)", "Minutes 04.09.2024 - lakeview"); a module or a service of an application is one of its components.
The upgrade reads every page again once (the next learning).

**Space pages open on their parts, not their teams** (an opening line listing the teams named an owner a dated change
had replaced next to its part; each part's owner now is in the table).

Released by the owner's decision with its gate not met. The server fix, on a copy of the lab's Prometheus metrics: the
released 0.11.7 filed 185 values written with their port as servers; 0.11.8 files none: the 185 are components on
their host, and the 182 whose metrics are node_* are each described as the node-exporter. Gate G-0.11.8, on a new
generated test wiki of 28 spaces and 2,541 pages (45 applications, components and services; 38 relations) written
after the code was settled, three builds with the lab's LLM (Qwen3.6-35B-A3B; gpt-oss-120b not tested): every space
page, the links page and both overviews written in 14 to 15 minutes, no older value stated as current, every space
named. The parts index found the own space of 36 of the 45 parts (0.11.7: 17) and 82 % of their other spaces (0.11.7:
38 %); the nine it missed are said only in free-form sentences ("We, the Okapi squad, run agentdesk, the actuarial
application", "In short: riskmap = risk application") that no pattern of the reader names, so the overview's
Applications table had 13 to 15 of the 18 applications, one space page left one of its parts out, and one links page
of three wrote how it was made ("the first 20 relations"). The relations read with their meaning: 13 of 38 (0.11.7:
1). The 6,000-page regression wiki: its checks met. Unit tests: 2,405 passed; browser tests: 26 passed. Reading such
free-form sentences with the LLM is the next release's.

Upgrade from 0.11.7: pip install the wheel on every host and restart the web servers (the workers and beat as usual);
nothing to run (tables unchanged, v20). INSTALL.txt, *From 0.11.7 to 0.11.8*.

## 0.11.7 — 2026-10-22

**Every space of a big wiki has its own Context page.** A Confluence wiki longer than what the overviews read whole
now gets a *Wiki space …* page for each space of 20 pages or more (40 spaces at most, the biggest first; were 200
pages and 6 spaces). A space whose pages have no tree of subjects (every page under its home, or pages imported at
its top) is summarized by its applications, components and services: the pages about each together. Two links of one
wiki reaching the same space give it one page (they gave two pages of one name, written in turn at every build); two
wikis on two sites with a space of the same key ("OPS") give two.

**Applications, components and services across the spaces.** For each part the pages describe, the learning now
keeps what it is (an application, a component of an application, a service), what it is part of, its own space (where
its own page is), the other spaces whose pages are about it and its latest dated change ("As of March, X runs on Y"
over an older page saying otherwise). Each space page gives its parts with their own space and what holds now;
*How the wiki spaces connect* is written from the relations the pages state between the parts of two spaces (calls,
reads from, sends data to, uses, runs on, monitors), each with the sentence of the latest page saying it; the
overviews are given the wiki's parts, and their Applications table is asked a row for each application the wiki
pages describe (40 at most, the most written about first; one still missing is named under the table); a new page
written without the LLM, **Applications, components and services**, lists them all, and each part's own page says
its kind and its spaces.

**The reading of the pages** (without the LLM): a table row naming the page's own part in another cell ("conveyor-ci
| tarn-cp | uses" on tarn-cp's page) is no longer read as one of its components; "X calls Y for the customer data" no
longer makes "customer data" (or a dashboard of that name) a second end; "X runs on Y" with Y a platform the pages
describe is read; "X is a service owned by the Y team" and "X is a component of Y owned by the Z team" give X's kind,
its whole and its owner. The upgrade reads every page again once (the next learning).

**One build writes them all.** `context.max_llm_calls` is 60 by default (was 12); the space pages leave 3 calls to
the links page and the two overviews. The first build of a wiki of 30 spaces asks the LLM about 40 times (39 on the
lab's 30-space test wiki, in 15 minutes); the next ones only for the spaces that changed.

Released by the owner's decision with its last gate not met. Gate G-0.11.7b, on a new generated test wiki of 27 spaces
and 2,615 pages (44 applications, components and services; 36 relations, 27 across spaces), three builds with the
lab's LLM (Qwen3.6-35B-A3B; gpt-oss-120b not tested): every space page, the links page and both overviews written in
14 to 17 minutes, nothing left or failed; the links page gave all 20 relations across spaces it was given and invented
none; the overview named every space. Not met: the parts index found the own space of 38 of the 44 parts (bar 90 %)
and 76 % of their other spaces (bar 80 %): six applications are said to be one in phrasings the reader does not read
yet ("x is the trading application, looked after by the y crew", "x (application): owned by ...", "The reporting
application x is maintained by ...") and a part's name with no hyphen, digit or capital ("lakeview") was not looked
for in page titles; so the overview's Applications table had 12 or 13 of the 19 applications, space pages missed one
to three of their parts, and two of them still gave an owner or a version that a dated change had replaced. On the
first test wiki (28 spaces) the parts index found every part's own space (45/45) and its other spaces (precision and
recall 1.0), and the reader found more of the relations than 0.11.6.1 with fewer wrong ones. The 6,000-page regression
wiki: its summary checks met. Unit tests: 2,396 passed; browser tests: 26 passed. The reading of those phrasings, of
Page Properties and of catalog tables ("Name | Type | Owner") is the next release's.

Upgrade from 0.11.6.1: pip install the wheel on every host and restart the web servers (the workers and beat as
usual); nothing to run (tables unchanged, v20). INSTALL.txt, *From 0.11.6.1 to 0.11.7*.

## 0.11.6.1 — 2026-10-21

**A wiki of many spaces stays whole in the overviews.** *How the system works* and *Technical overview* now read a
Confluence wiki space by space: a space that has its own page (*Wiki space …*) from that page, every other space of
the wiki from its own pages, as before 0.11.6; the spaces without a page are named. In 0.11.6 the overviews read
such a wiki through its space pages alone, so that a wiki of 30 spaces, one or two of them big enough for a page of
their own, lost the others. The overviews also keep every document's applications in their Applications table.

**Which spaces get a page of their own is a setting.** `context.space_min_pages` (200 pages by default) and
`context.space_pages_max` (6 spaces by default, the biggest first). For a wiki of many small spaces, lower the first
and raise the second; each space page is one LLM call (two when it is asked again) when its space changes, within
`context.max_llm_calls`, so a first build of many space pages can take a few nights, or one build with a higher
`context.max_llm_calls`.

Checked without the LLM: on a generated wiki of 32 spaces and about 3,000 pages with two space pages written, the
overviews' input names all 32 spaces and stays in the wiki's room; with no space page it is 0.11.5's input; on the
three test databases of 0.11.5 and 0.11.6 (with and without a big wiki) every summary page's input is the same as in
0.11.6 until a space page is written. Browser tests: 26 passed on the lab's Superset 6.1; unit tests: 2,379. The
sentence that keeps every document's applications in the Applications table is not measured with the LLM.

Upgrade from 0.11.6: pip install the wheel on every host and restart the web servers (the workers and beat as usual);
nothing to run (tables unchanged, v20). INSTALL.txt, *From 0.11.6 to 0.11.6.1*.

## 0.11.6 — 2026-10-21

**How the wiki spaces connect.** With two big wiki spaces or more, a new Context page, *How the wiki spaces connect*,
shows which subjects of one space the pages of another name, and what for. The links are counted from the pages
themselves, without the LLM: a subject's pages that name another subject (two pages at least), each link with the
sentence of the latest page that says it. The page has a table of the links between the spaces (a row for each of the
main ones: it is asked again once when one is left out, as a space page is for a subject) and draws them.

**How the system works from the space pages.** The space pages and that page are written first in a build, then the
two overviews. *How the system works* and *Technical overview* now read a big wiki through its spaces' own pages as
they are at that moment (a person's corrected version of a space page counts) and how they connect, in the place and
the room of the wiki's own pages; *How the system works* gets a section on the wiki's spaces. So the overviews give the
current values the space pages give, no longer the old ones of the wiki's most linked pages. A wiki without such
spaces, and any other document, is read exactly as before (those pages are not written again).

Measured on the generated Confluence wiki of 6,006 pages (28 subjects in 5 spaces, 12 facts changed by newer pages),
on the copy of it kept out of the tuning, in 5 builds: the links page gave 19 or 20 of the 20 main links between the
spaces each time and never a link the pages do not state, and its diagram drew only real links; How the system works
never gave an older value as the current one (0.11.4 did in each of 9 runs), named the 5 spaces each time, and named
on average 13.8 of the other documents' 24 names (0.11.4: 9.4); the Technical overview never gave an older value as
current either. The registered gate was not met as scored only because its scorer read "the 2024 pages" (the pages of
2024) on a space page as a count of pages; 0.11.6 was released by the owner's decision. Browser tests: 26 passed on
the lab's Superset 6.1; unit tests: 2,377.

Upgrade from 0.11.5: pip install the wheel on every host and restart the web servers (the workers and beat as usual);
nothing to run (tables unchanged, v20). With a big wiki read since 0.11.5, the next build writes the links page and the
two overviews again (three more LLM calls). INSTALL.txt, *From 0.11.5 to 0.11.6*.

## 0.11.5 — 2026-10-21

**A page per big wiki space.** A Confluence wiki of thousands of pages on many subjects is now summarized space by
space: each space of 200 pages or more (six at most, the biggest first) gets a Context page of its own, *Wiki space
<name>*, right after the two overviews. It holds one table, a row per subject of the space (the branches of its page
tree): what the subject is and what holds now, as the most recent pages say (its owner, hosts, versions, schedules;
where a page says since when something holds, what that replaced and since when), then the space's main pages. The
wiki reader now keeps the day each page was last changed (Confluence's version date) and its place in the wiki's tree
(its parents); where two pages disagree, the space page follows the one changed last, and where the newest page does
not settle it, it says that the pages disagree, each statement with its day: it never guesses. Before it is saved, a
space page is checked: when it leaves out a subject of its space, names what its pages never give (a host name the
LLM completed itself) or guesses from what is usual ("typically", "we assume"), the LLM is asked once to write it
again (one more call, counted in context.max_llm_calls); a made-up name or a guess still there after that is taken
out with its sentence.

**The overviews stay as they were.** *How the system works* and *Technical overview* read every document exactly as
in 0.11.4: their inputs are the same bytes, so the upgrade does not write them again. With a very big wiki they can
still give an older value as the current one, as 0.11.4 does; the space pages give the current values. Next: the
overview written from the space pages, and a page of the links between the spaces.

Measured on a generated Confluence wiki of 6,006 pages (28 subjects in 5 spaces, 12 facts changed by newer pages), on
a second copy of it laid out differently and kept out of the tuning: in 3 builds, the 15 space pages named every
subject of their space (28 of 28) and none guessed between pages; read one by one, none gave an older value as the
current one and none named something the wiki never gives. The registered gate was not met as scored: its scorer
counted "30 days" written for the wiki's "thirty days" as made up, and a sentence starting "Historically, ..." as an
older value given as current; each was checked against the wiki, and 0.11.5 was released by the owner's decision.
Before that, 2 test builds on the first wiki: 10 of 10 space pages right. The overviews read exactly what they read in
0.11.4. Browser tests: 26 passed on the lab's Superset 6.1; unit tests: 2,373.

Upgrade from 0.11.4: pip install the wheel on every host and restart the web servers (the workers and beat as usual);
nothing to run (tables unchanged, v20). The space pages come after the wiki's next reading with 0.11.5 (its pages then
say their day and their parents): **Read again** on the wiki's row in Documents and sites brings them sooner. The
first build after that writes up to six more pages: with the default context.max_llm_calls (12), some application
pages can wait for the next build. INSTALL.txt, *From 0.11.4 to 0.11.5*.

## 0.11.4 — 2026-10-21

**Several values of the categories changed at once.** In Knowledge → Categories each value has a box to tick (the
header's box ticks every value shown; the fixed aspects have none). A bar above the list then puts the values chosen
in a category or a subcategory at once (a subcategory is listed after the category it is inside, e.g. *Component ›
Exporters*), each as when dropped on the System map, with its links, items and other names (a value still proposed
moves too; a value whose name is already used there is said, not merged); or gives each one the same link to one
other value, for instance every server chosen "is scraped by" the component node_exporter, with what the link is,
what it does and its way, approved at once. A value already linked so keeps its link as written; a value still
proposed waits for its approval. Admins get an Undo of the links just added.

**One description on many links.** In a value's Links… (Categories, or the System map's panel), links are ticked
(or all of them) and what they are and what they do are written on all of them at once; an empty field keeps each
link's own text; their parts, way, kind and state do not change. Admins can also remove the links ticked.

**What was refused earlier, out of the way.** At the very bottom of To review, folded in small letters, *Refused
earlier* lists the values refused (or removed, or retired) and the links of the System map refused, the latest
first; it is read only when opened and never counted in what waits. Each can be proposed again (back in its group
above) or used again at once when it can be: a value with the name of one in use, or a link whose part is not in
use, says why not. A value refused lost its links and items then; the next learning proposes them again.

**Fixed.** Moving a value into a category that holds a refused value of the same name failed with a server error (the
System map's drag too): the refused one gives way, what was refused with it (items, links) kept, still refused, on
the moved value.

**A wiki of thousands of pages on many subjects: checked, not changed yet.** Measured on a generated Confluence wiki
of 6,006 pages on 28 subjects in 5 spaces, 12 of its facts changed by newer pages: the summaries of 0.11.3 do not
cover such a wiki well. 6 of the 28 subjects never reach what the summaries are written from, and in every run an
older value was stated as the current one. A change that fixes both (each page's last-changed day kept, every branch
of the wiki's tree given room, the most recent page followed where pages disagree: 28 of 28 subjects, no older value
stated as current in 12 page runs) is not in this release: with it, the overview pages named fewer of the other
documents' applications when such a big wiki is present. It comes in a next release once that is solved.

Measured before the release under a rule written before its runs (gate G-0.11.4, NOTES 2026-10-20 23:40, and its
amendment of 2026-10-21 00:30 that holds the wiki change back) on the frozen build 8980dc4, the release's code: the
browser tests of every page against the lab's Superset 6.1 running it, with the tests that write, 26 passed (1
skipped: the one that asks the LLM a question), the new one included (three values ticked in Categories put in a
subcategory made for the test, then each linked to a fourth value; the three links described together from its Links…;
a value refused shown in To review's folded list and proposed again; nothing left behind); the unit tests: 2360
passed, 6 of them new (values moved together, a refused value of the same name giving way, links from many values to
one, a link already there kept as written, one description on many links, what was refused listed apart and added
back). 1,000 values put in a category of 5,000 in 1.3 s, and linked in 1.3 s. The agent's answers are not measured
again: no code they run changes (0.11.1's measure stands).

Upgrade from 0.11.3: pip install the wheel on every host and restart the web servers (the workers and beat as usual);
nothing to run (tables unchanged, v20). Browsers load the new page files at once (their names carry their content's
hash). INSTALL.txt, *From 0.11.3 to 0.11.4*.

## 0.11.3 — 2026-10-19

**The chat opens from a robot at the bottom right of Superset's pages.** The Chat tab of Superset's top bar is
replaced by a round robot button in the bottom-right corner of every Superset page (dashboards, charts, datasets,
SQL Lab), for everyone who may use the chat. A click opens the chat panel as before (docked on the right or
floating, with the same ⧉, ⤢ and × buttons); the robot hides while the chat is open and comes back when it is
closed. Ctrl-, Cmd-, Shift- or middle-click on the robot opens the full chat page, as the tab did. The robot is not
shown on the chat's own pages. The new setting `agent.launcher` (Settings, Agent: *Open the chat with*) gives back
the top bar's tab with `tab`; the default is `robot`. (There is no 0.11.2.)

Measured before the release under a rule written before its runs (gate G-0.11.3, NOTES 2026-10-19 18:30) on the frozen
build 04f8390, the release's code: the browser tests of every page against the lab's Superset 6.1 running it, 23
passed (3 skipped: the ones that write or ask the LLM), the new one included (the robot at the bottom right, the top
bar's Chat tab hidden, the chat panel opened by the robot and closed, no page error); the unit tests: 2354 passed. The
agent's answers are not measured again: no file the agent reads changes (0.11.1's measure stands).

Upgrade from 0.11.1.1: pip install the wheel on every host and restart the web servers (the workers and beat as
usual); nothing to run (tables unchanged, v20). Browsers load the new page files at once (their names carry their
content's hash). INSTALL.txt, *From 0.11.1.1 to 0.11.3*.

## 0.11.1.1 — 2026-10-18

A fix of the learning that stayed at its step "search index and embeddings" and never finished.

* **A reading of the documents ends in time**: a reading (the learning's step, the hourly one, the one after a
  document is read) stops its embeddings at its time (`embed.max_minutes`, 45; the learning's step: what is left of
  the run's time, ten minutes at least) and the next reading, hourly, embeds the pieces left. A whole wiki or
  repository embedded again by an embedding model on CPUs took hours, and the learning waited for it.
* **One reading at a time**: the reading's lease is renewed while it runs. It ran out after 30 minutes, and the
  hourly reading and the documents read then started readings of their own at the same time, embedding the same
  pieces twice and slowing each other down. A reading asked meanwhile is done once more only while time is left, else
  by the next reading (each one asked meanwhile made the running reading read once more, without end).
* **New documents in the search sooner**: a document read during a long embedding gets its pieces a minute later at
  most (the embeddings stop for it and go on after), found by their words at once.
* **The step shows what it does**: "running (embeddings: 400 of 2,000)" in the learning runs of Settings, saved as it
  goes, so that a long step is never taken for a run whose process stopped.
* **A worker's time limit is the worker's**: Celery's time limit now stops the reading instead of being taken for the
  error of one of its parts (the reading went on to the hard limit, which killed the worker and left the run
  "running").
* `superset supagent index --minutes N`: readings one after the other until every piece has its vector or N minutes
  are over (a big backlog of pieces embedded at once), with what the reading does every 30 seconds.

Measured before the release under a rule written before any result (gate G-0.11.1.1, NOTES 2026-10-18 11:5x) on the
frozen build 8c4251c, the release's code. On a copy of the lab's database with a repository like a team's (467 files,
2.5 MB of shell scripts and Python), an embedding service slowed to 1.5 s per batch, the lease shortened to 60 s and
another process asking for a reading every 20 s: 0.11.1's reading was joined by a second one 68 s in and showed
nothing while it ran; 8c4251c's reading ended at its time (243 s for 240), the pieces it could not embed left for the
next reading, with one lease holder, the other process's 12 requests all waiting, and its progress every 12 s at most.
A learning run on the copy with the lab's embedding model and every piece without its vector: done in 130 s, its step
"search index and embeddings" 112 s with 2,000 pieces embedded and 2,848 left for the next readings, its progress
shown in Settings while it ran. The unit tests: 2351 passed (12 new); the knowledge store's 16 against PostgreSQL
18.6: passed. The agent's answers are not measured again: no file the agent reads changes (0.11.1's measure stands).

Upgrade from 0.11.1: pip install the wheel on every host, restart the web servers, the workers and beat; nothing to
run (tables unchanged, v20). New setting: embed.max_minutes (45). INSTALL.txt, *From 0.11.1 to 0.11.1.1*.

## 0.11.1 — 2026-10-17

A quality round on what the agent learns from the team's documents and code: the reader, the System map's learning
and the Context's writer, and the fixes of every item 0.11.0's review left reported only. Measured on the release
build itself (the release is the measured commit, byte for byte).

The reader of documents and code
* **Fewer wrong links read**: in a table of components with their application and their team, the team owns the
  application when every component of it says the same team (16 wrong component-to-team links gone on a lab corpus); a
  database whose row says it lives "on" a shared cluster is no longer put on that cluster's servers; in a Traefik
  configuration (file provider, YAML or TOML), a server under a service's load balancer is that service running there,
  not a call to the server; "routes to X on group-a" puts X on the group instead of a second call.
* **Never stalled by a long line**: every heading, arrow and sentence pattern of the reader is linear on a line with a
  long run of spaces (a configuration comment or a table padded with spaces): 60,000 spaces took for ever, now about
  0.1 s.
* **Ansible and inventories at size**: an Ansible inventory in YAML of 10,000 hosts is read in about a second (each
  host's line was looked for from the top of the file); a host in the inventory (a CMDB) keeps its whole name ("Node
  7" was "Node"), for the learning and for the agent's tools that walk it.

The System map's learning
* **Values filed in the right category more often**: a part the reading marks as another organization's is no longer
  filed as one of the team's own services when the team has no category for externals; the category cues come from
  every statement that names a part, not only the first one read; an environment goes to the team's category whose
  description names it (a "landscape" for prod, preprod, int); a value that has parts of its own is never moved down
  into its whole's inner category.
* **Fewer wrong links**: a part is not proposed as part of a whole it already reaches through another whole of
  another category (a server and the environment of its group); proposals of an earlier learning stay in To review.
* **One value per thing**: the team words of other languages known to the merge include "tribu" (as "équipe",
  "equipo", "squadra", "Mannschaft").
* **Faster on big wikis**: the learned links no longer stated are checked against the documents in one pass (was one
  scan of every document per link); after a minute, the links not yet checked are kept as written.

The Context's writer
* **Pages a new member of the team reads best**: the overview's applications in one table (application, what it
  does, its data), the technical overview's data sources in one table, "Not known yet" in five points at most, one
  spelling per part, each source cited once per paragraph and after each table, no long lists of names.
* **Checked before it is saved**: a citation to evidence that does not exist is left out, a count sentence is left
  out ("There are 42 servers."; a count that introduces names keeps the names), "In short" is moved first, a diagram
  the LLM drew itself is left out (the page draws the relations); what is only said in the build's steps: a page
  with no "In short", with no citation, a name the evidence never gives, one part written two ways.
* **No counts handed to the LLM**: the relations, the wiki digests and the overview's brief give none.
* **The relations diagram**: one box per part ("Checkout API", "checkout_api" and "checkout-api (prod)" are one),
  several relations between two parts on one line, never a part pointing to itself, 24 parts at most.
* **Wiki space, part and repository pages**: the central pages first (40 at most, "with a diagram"), the parts most
  described first, a part's languages and first files, a repository's folders biggest first; no counts.
* **The light LLM context** never shows a heading with nothing under it.

The items 0.11.0 reported (each with its test)
* **Row-level security**: the agent's tools that write their own SQL (comparisons, the records about a part, the
  repeated keys, the logs compared) refuse a dataset with row-level security filters for the user, as the SQL tools
  do since 0.11.0; describe_data leaves out such an index's profile.
* **Chart anomalies**: only the dashboards and charts the user may see are found; "not there" and "not yours" are
  said the same way.
* **Exports**: a file the agent wrote is attached again only by the person who made it (a file of an earlier
  version, with no owner, is not).
* **Periods**: a bound at 24:00 is the next day's 00:00; an impossible date or time is no bound (every check of the
  query ran before, none was skipped).
* **The catalog**: a whole catalog of the wrong shape is refused (400), never a server error.
* **Settings and secrets**: `llm.extra_headers`'s values masked where secrets are (the settings page, the command
  line, backups; a backup restored elsewhere needs them set again); the LLM test shows nothing of the token; the
  schema version is never lowered by an older version's init.
* **The search**: a group's memories are found by its members (they were indexed for no group); a full sync reads
  one document's text at a time.
* **Grafana and OpenSearch Dashboards**: a role given through a Superset group opens them; panels under an open row
  are that row's; interval variables replaced whole; a draft approved twice at once creates one rule; a label value
  with a quote escaped; the cache drops its expired answers.
* `LIMIT 1.5` is a tool error, not a crash.

Measured before the release under a rule written before any result (gate G-0.11.1, NOTES 2026-10-17 11:2x) on the
frozen build 810326f, the release's code, with Qwen3.6-35B-A3B (llama.cpp, its server restarted first). The agent: the
main open set on the small model's profile 162 of 162 right (the rule: at most 3 misses), 0 wrong without a mark (the
rule: 2); the observability open set on the big model's profile forced 28 of 29 (the rule: 27), 1 wrong without a mark
(the rule: 1). The learning, with no LLM, against 0.11.0 on the same corpora: the values filed in the right category
0.9461 -> 0.9582 on average over six development corpora, none lower (the owner's formats 0.7984 -> 0.8374); link
precision 0.928 -> 0.985 and 0.833 -> 0.857 on two of them, none lower; a blind held-out corpus, scored once on each
build: 0.6344 and 0.874 on both, no change. The Context written on a lab with the LLM: its three summary pages pass
every check (In short first, no count sentence, every citation within the evidence, one box per part, no unknown part
in the diagrams). Every page in a browser: 25 passed. The unit tests: 2339 passed. Not measured: gpt-oss-120b.

Known limits: a draft alert rule whose approval was cut by a stopped process (between its claim and Grafana's answer)
stays out of To review; a page written in another language than English is always said to have no "In short" in
the build's checks (it is not changed). Not measured: gpt-oss-120b.

Upgrade from 0.11.0: pip install the wheel on every host, restart the web servers, the workers and beat; nothing to
run (tables unchanged, v20). The next learning reads the documents and the code again; the next Context build
writes every summary, wiki space, repository and part page again, and they wait in To review. INSTALL.txt, *From
0.11.0 to 0.11.1*.

## 0.11.0 — 2026-10-17

The final release of this series: the owner's nine requests of 17 October 2026, a review of the code (the agent and
its tools, the API, the pages, the integrations, the System map's learning and the readers of repositories), tests of
every route and of every page, and a user guide (docs/USER-GUIDE.md).

The agent's context, in tiers (`agent.context_tiers`, on)
* **What the team keeps comes first, each said once**: the catalog's rules (in the instructions), the memories, the
  team's words, where the data is and the learned answers are given whole, before anything else. A copy is left out: a
  memory that says what another memory or a rule of the team says (the same words in the same order, once case,
  punctuation, plurals and small words are set aside), a learned answer that runs the same query with the same tool on
  the same database as another. Two texts that differ in what they say are never one: another word, number, unit,
  negation ("don't" is "do not"), operator or sign ("> 500" and "< 500", "UTC -2" and "UTC +2"), modal verb ("must",
  "may"), condition, or a quoted value as written ('FAILED' and 'failed') keeps both, and To review lists the two when
  they are alike, for a person to decide.
* **Then the chat**: the last complete exchange always (the last question answered and all after it), then the older
  messages, the newest first, in the room the first tier and the tools leave (half of the model's window, about four
  characters a token; a server that states no window counts as 64k), never starting with an answer. A long chat no
  longer fills a small model's window.
* **Then the documentation, chosen**: the knowledge found for the question (the catalog's and the agent's entries take
  the room first, up to half of it, the documents and the Context after), and the LLM context's lines about the
  question, in the room that is left, never the whole page: a line is given when its head names a word of the
  question, or it names much of it, or a name the question writes, or it is the main data of a database the question
  is about; a line of an entry the search gave already is left out. A question the LLM context says nothing about gets
  none of it. On a lab's 24,000-character LLM context: 1,200 to 6,500 characters a question, nothing for a question
  about a runbook. The page's formulas still count as said when the queries' conditions are checked, as when it was
  given whole.
* Off (`agent.context_tiers` = false): as 0.10.12.

To review
* **Duplicates**: a memory (a person's own, a group's, or a person's copy of the team's), a catalog entry or a learned
  answer (the same query) said more than once: one warning per set, the oldest kept, the copies removed or disabled in
  one click; two alike that may repeat or contradict each other (70 % of their words in common or more): said with
  both, for a person to decide. Found in 0.01 s on a lab (a rule saved four times).

The learning's history
* **Kept 30 days** (`learn.history_days`): the runs (learning, classification, Context, backups, restores, documents)
  finished before are removed every hour with the changes they found; the last run of each kind is kept whatever its
  age, a run still going never. 0: kept for ever.

The Context's documents
* **Written for a new member of the team**: "In short" first, how things work and why, one name for one thing, a table
  where it compares, citations once per paragraph; nothing that does not help understanding (no counts of objects,
  documents or pages, no long lists of metric or field names: the evidence the writer reads carries no counts either).
* **A relations diagram** at the end of the overview, the technical overview (how the parts run on and connect to each
  other) and each application's page, built from what the documents and the code state (the most stated first, 30 at
  most; never written by the LLM), drawn by the page with no library; its lines ("A -> B : calls") stay readable in
  the PDF and Word exports and in the search. The pages are written again at the next Context build and wait in To
  review (`context.review`).

Backups
* **Cleaned by number and by age**: the last `backup.keep` (14) and none older than `backup.keep_days` (30; the newest
  always kept); what a stopped backup left is removed after a day; cleaned every hour, not only after a backup.
* **Restore… in Settings**: a backup of the server, or a file brought from elsewhere (one downloaded before, another
  Superset's), checked as a backup this version can restore (`backup.upload_max_mb`, 2048), then the parts to put
  back; the present state is saved first, as before.

The usage page
* Every figure checked against the database (calls, tokens sent and written, prompt cache share, errors, largest
  context, time per call, answers, LLM and tool calls per answer, sent back by the checks): equal. Corrected: the
  hours and days by the viewer's time zone name (a period over a change of summer time counted an hour off); the
  answers' figures over every answer of the period (they were over the 50,000 slowest); the context size of the calls
  that have one (a failed call's 0 no longer lowers it).
* **The Servers card shows the disk Superset is on** (its home and its installation: the disk of /data when Superset
  lives there), with what it holds and its free space; no longer every mount of the host.

The review of the code
* **The agent**: an answer's worker closes its database session before the answer runs (no transaction left open for
  the length of an answer); the LLM client blames a field the server refuses only when the server names it, and its
  retries stay within the call's time.
* **Rights**: a person's own memory changed only by them and an admin; a note's sharing checked as when it is made;
  replacing the catalog from a file takes the right to delete; an approved link removed only with the right to delete;
  a viewer gets the part links of the parts their map shows only; a learned answer's check run as the person; an
  answer's files checked by id.
* **Requests**: a number a request sends that is not one: its default taken or a 400, never a server error; one
  question at a time per chat (its row locked: two tabs no longer answer it twice); a value's name matched exactly (a
  "_" or "%" in it is no pattern); the group memories listed.
* **Speed and memory**: the Knowledge tab and the documents list never load a wiki's text or pages (the database
  counts them); the search's hourly sync reads only the pieces' hashes; a wiki space read batch by batch, its pages'
  text dropped once read.
* **Documents**: a document holding a NUL character read and saved; one that cannot be saved said, not retried every
  hour; a reading claimed (two workers never read one document at once); a worker's time limit is no document error; a
  repository file refused for now kept as it was.
* **Runs**: a run says it is alive with each progress it saves and is taken for dead from its last word, not from its
  start (a Context build of hours is no longer marked interrupted and started a second time); Stop says a backup or a
  restore cannot be stopped; the Servers card forgets a host gone for a week.
* **Backups**: zip64 (beyond 4 GB), no half-written file left by a failed backup, the daily one due by the server's
  date (a file brought from elsewhere counts for none); a documents restore keeps what was understood of them.
* **The Context**: an application's name counted once per text it is in.
* **The pages**: Approve or Reject all shown decides only the cards still shown (it approved again a value rejected
  alone, and never sent the last); a link line of the System map opens its panel, an edit on the map is drawn at once,
  and a description being typed survives the map's refresh; "Keep the LLM calls (days)" is saved; a refused Settings
  save says why, in red, and keeps the other cards' unsaved edits; a double click or Enter twice asks once, and Ask
  again never stops the answer being written; the docked chat takes the keyboard only when its page has it; the usage
  page keeps its figures and says the error when a request fails, and draws only the latest choice; confirmations and
  explanations show above the full-screen map; a document's pages drawn 500 at a time (50,000 pages: the panel opens
  in 0.1 s, a removal takes 0.01 s); Merge asks first and is an Admin's; the labels say who can act.
* **The learning**: an Ansible inventory whose host is written with its SSH port is read (the whole inventory was
  lost), so are a range with a step, a huge range, a play whose hosts are a range, vars_files given as one string and
  templated Kubernetes manifests; a long run of spaces in a heading no longer stalls the reading (minutes before);
  forget-learned keeps the indices a person gave a value on the System map; an index activated again brings back only
  the fields it took with it; a value's name is never matched as a pattern ("db_1" was taken for "db01"); a relations
  diagram says a part once ("x" and "x (prod)"); a link a person corrected in To review (turned round, another kind)
  is never withdrawn by the next learning.
* **Integrations and the command line**: a PDF export of a page whose table header is taller than a page ends (it
  added pages for ever); a yes/no setting refuses a word that is neither (a typo turned a TLS check off) and a JSON
  setting a value of another shape than its default; the secret of OpenSearch Dashboards is never said in an error (it
  reached the dashboards list, the Settings test and the LLM); a saved object whose aggregation reads itself no longer
  breaks the reading; a dashboards list item of a long ref no longer blocks every later listing; settings --unset of
  an unknown key and restore of a file that is no backup say so instead of a traceback; a drafted alert rule keeps the
  team grafana.rule_labels fixes.
* **After the gate** (security and crash fixes of the agent's tools, each with its unit test, not measured with the
  LLM): the SQL tools refuse SELECT … INTO (it ran as CREATE TABLE) and a query that reads a dataset with row-level
  security filters for the user (they apply to a chart or Explore of the dataset); a scheduled report goes only to the
  allowed e-mail domains, as an e-mail sent now; the agent makes a note the team's only for a user who may share, and
  deletes another person's note only for one who may delete; a catalog entry of the wrong shape is refused and no
  longer breaks the catalog for everyone; a day at the end of the calendar (9999-12-31 and the day after) no longer
  breaks its chat.

Tests
* Every route: each read answered for an admin without a server error, the four pages drawn, each write refused to a
  person without the AI role, each write given an empty or wrong body answered with an error, never a 500.
* Every page in a browser (tests/ui, Playwright, against a running Superset: SUPAGENT_UI_URL, SUPAGENT_UI_PASSWORD):
  the chat and its panels, every tab and sub-tab of the Data dictionary, the entry and import panels, a Context page
  and its diagram, the search, the System map, every section of the Settings, the Restore panel, the backups and runs
  lists, the usage page and its Servers card, the chat panel on Superset's pages, every "i" explanation; a write cycle
  with SUPAGENT_UI_WRITE=1, a question with SUPAGENT_UI_ASK=1; skipped without them (on a lab: 25 passed).

Measured before the release under a rule written before any result (gate G-0.11 and its amendments, the context in
tiers on), on the frozen build 5def04c with Qwen3.6-35B-A3B (llama.cpp, its server restarted first), one round of each
open set: the main open set on the small model's profile (the lab's server states a 64k window) 160 of 162 right (the
rule: at most 3 misses), 2 wrong without a mark (the rule: 2), both in one chain that left a sales channel out of a
revenue, a miss also seen before the tiers; the observability open set on the big model's profile forced (the LLM
context given as its lines about the question) 29 of 29, none wrong (the rule: 27 and 1). 0.11.0's prompt files (the
agent, its budget, the context's tiers, the search, the memories, the LLM context) are those measured; its tools
changed only by the security and crash fixes listed above. Every page in a browser (tests/ui against the lab, with the
write cycle and a question): 25 passed. A Context built with the new writer on the lab: three summary pages written
again in 125 s (3 LLM calls), each ending with its relations diagram, no counts. The unit tests: 2285 passed. Not
measured: gpt-oss-120b.

Known limits: the agent's tools that need access to a whole database (comparisons, the records about a part, a table's
profile) read it as SQL Lab does for a user with that access, without row-level security filters: give such access
only to people the filters do not separate. Not measured: gpt-oss-120b (the gate ran Qwen3.6-35B-A3B).

Upgrade from 0.10.12.1: pip install the wheel on every host, restart the web servers, the workers and beat; nothing to
run (tables unchanged, v20). New settings: `agent.context_tiers` (on), `learn.history_days` (30),
`backup.keep_days` (30), `backup.upload_max_mb` (2048). The learning's runs older than 30 days and the backups older
than 30 days (beyond the newest) are removed at the first hourly tick: set them first if you keep more. The Context's
pages are written again at the next build and wait in To review. INSTALL.txt, *From 0.10.12.1 to 0.11.0*.

## 0.10.12.1 — 2026-10-16

A correction of 0.10.12's summaries, found by reading its change again the same evening: each document's room in a
summary page was the same (the summary's 24,000 characters shared by six documents), so a wiki of 5,000 pages had the
room of a three-page one: about nine of its central pages. A document's room now follows its number of pages (a small
one keeps its text, 3,000 characters at most; the ones of many pages share the rest, 30,000 in all), and each central
page is given in fewer words (its first 160 characters): a wiki of 5,000 pages among five small documents gives some
hundred of its central pages. What a summary reads of a wiki is then: those central pages (the most linked to by its
other pages), and the relations its pages state (the 80 most stated, from every page the understanding read).

Not measured with an LLM: released by the owner's decision without a gate, as 0.10.12; checked before it, the unit
tests (2212 passed) and the deny-list. On the lab's 11 documents, the summary's evidence gives each document a room
following its pages (222 pages: 10,829 characters and 74 of its pages; the smallest, 3,000), a summary page's evidence
about 40,000 characters.

Upgrade from 0.10.12: pip install the wheel on every host, restart the web servers, the workers and beat; nothing to
run (tables unchanged, v20; no new setting). The summaries are written again at the next Context build (the Context
tab's Build now, or the nightly one); a summary page that exists waits in To review for a person's validation
(`context.review`, on): approve it there. INSTALL.txt, *From 0.10.12 to 0.10.12.1*.

## 0.10.12 — 2026-10-16

Released by the owner's decision without the measurement runs of a gate ("release the fixes on 0.10.12 without
validating it this time", 16 October): checked before it, the unit tests and the deny-list only. It brings the team's
requests of 16 October evening, the agent's fixes of the development rounds after 0.10.11, and 0.10.11.1 and
0.10.11.2.

Not measured: released by the owner's decision without the measurement runs of a gate (no LLM run); checked before it,
the unit tests (2211 passed) and the deny-list. The new summaries' evidence was built on the lab's 11 documents
without an LLM: 600 relations found across their pages, a summary page's evidence about 33,000 characters.

What the team asked
* **Saving what the agent learned is fast**: after every save (a learned answer edited, confirmed or rejected, a
  catalog entry, a memory, a page removed) the knowledge store behind the agent's search read every piece of the
  knowledge (its text, its vector, its categories, its words) and kept the saved kind's: 0.47 ms a piece, minutes with
  a wiki of thousands of pages, the page saying "updating the agent's search" all along. Now the kinds saved are read
  as such, and one document's change reads that document's pieces only.
* **The summary of a wiki of thousands of pages**: the Context's summary pages (How the system works, Technical
  overview, an application's page) were written from the first 3,000 characters of six documents: a wiki of 5,000
  pages gave its first page. They now read each document's digest (its central pages, the most linked to by its other
  pages, each with its first lines) and the relations the documents and the code state about the parts (A calls B,
  runs on C, depends on D..., with the number of pages stating each): the chains between applications come from every
  page. An application's page gets the relations that name it. The main applications are counted over every page.
* **A wiki of more than 5,000 pages**: one document reads up to 50,000 pages (was 5,000); a new one, 2,000 (was 200).
  The list of documents never loads a wiki's text and sends a document's pages only when they are few (its number
  otherwise).
* **Repositories of scripts, custom folders and libraries**: a repository's code is read by default (was its
  documentation and text files only); one asked for its documentation that has none has its code read (it was an
  error, "no text file", and nothing was read); a file without an extension is read anywhere when it is a script
  (its first line is #!: ops/backup, deploy/run), as before in bin/ and scripts/; a build folder's scripts are read
  (build/deploy.sh; what a build left there is not); more scripts and configuration are read (csh, fish, awk, sed, Tcl,
  VBScript, Puppet, Salt, RPM specs, PL/SQL, DDL, HQL, Nomad, Rego, Bicep, Jsonnet, CUE, Nix, Bazel, CMake...);
  20,000 files are listed (was 5,000). A role's copied files and certificates are never taken for scripts.

Answers
* **A last text that only says the work is done** ("The answer is complete. All tasks have been done.", after the work
  plan's last update) is never the answer: the answer written before it is given, or the model is asked once for the
  whole answer.
* **Rows linked to a period's rows, taken by their own date**: "the net revenue of the week", defined in the chat as
  the week's sold orders minus the refunds of those orders, answered with the refunds made in the week (their own
  return date): two different sets of orders. The answer is sent back once to use the reading the question means and
  to say which; the key reading is named when a definition in the chat ties the rows. Found only on the queries whose
  results give the answer's figures (a query tried and dropped is not the answer's reading).
* **A question of what depends on what, answered from a table**: "which applications depend on them?" answered from
  an inventory table, the System map never read, missed a link only the map has. Any data query no longer spares the
  System map: only a figure asked (a count, a ranking, a total) answered from the data does.
* **The query an answer wrote is run** when the answer ran no data query, also after a lookup of the table's
  description: "And on the 23rd?" was answered twice with the SQL written in the text and an invented figure.
* **The first rows ordered by a label are sent back before they run**: "the server with the least available memory"
  queried with ORDER BY 1 ASC LIMIT 1 over (server, its minimum) gave the first server by name. A query keeping five
  rows or fewer of its groups, ordered by a label it groups by (not a time bucket), is sent back once to order by the
  figure; sent again unchanged, it runs.

Also in 0.10.12: 0.10.11.1 and 0.10.11.2 (a chat that froze the browser, chats deleted from the command line, the
servers' CPU, memory and disks in the usage page, several pages of a document removed at once, the steps kept whole).

Upgrade from 0.10.11.2, 0.10.11.1 or 0.10.11: pip install the wheel on every host, restart the web servers, the workers
and beat; nothing to run (tables unchanged, v20; no new setting). A repository document keeps the choice it was saved
with: edit it and choose *All its code too* to have its scripts and libraries read (a new one reads them; one without
documentation has its code read anyway). A wiki: raise its *Pages or files at most* (Edit) above its number of pages;
the Context's summaries are written again at its next build (the Context tab's Build now, or the nightly build).
INSTALL.txt, *From 0.10.11.2 to 0.10.12*.

Known gaps
* Not measured: no gate run (the owner's decision). The agent's fixes were measured in development rounds only (main
  open set 158 to 159 of 162, observability 26 to 28 of 29; an A/B run of the observability set the same day gave 0.10.12
  27 and 29, 0.10.11 29 and 28: a round's variance). The new summaries were checked on the lab's 11 documents (600
  relations found, a summary page's evidence about 33,000 characters) without an LLM run, not on a wiki of thousands of
  pages.
* The relations come from what the understanding reads (calls, runs on, uses, depends on, connects to... written in
  the forms it knows: configuration, code, tables, sentences of those forms); a relation said otherwise in free prose is
  not stated, and the summary says "not known yet" where nothing states it.

## 0.10.11.2 — 2026-10-16

A correction of 0.10.11.1, found by reading its change again the same day: it also cut the steps an answer keeps
(each step's arguments over 4,000 characters), and those steps are read by more than the page: *Helpful* keeps an
answer's query as an example for similar questions, and the learning reads the tables its queries name. A query of
8,851 characters would have been kept as its first 1,002. The steps are kept whole again; only the copy sent to the
chat page is cut. What 0.10.11.1 brought is unchanged, and an answer saved by 0.10.11.1 with a query that long (the
rare case) keeps the cut query: ask it again for a whole example.

Measured in the lab on the frozen build e14434c, as 0.10.11.1 was: a test now proves the point (a query of 5,000
characters and more, in a step saved by the agent's own code, is kept whole by Helpful while the page's copy is cut).
The two chats built like the one reported open as with 0.10.11.1: 0.2 s and 0.7 s, no long task in the page; the rows
of the heavy one, asked, in 4.9 s once. Two paths checked for the first time: a chat that did not finish drawing is
not opened again by itself (the page says so, nothing drawn) and Open it draws it with no long task; the chat panel
opened on a Superset page with each heavy chat answers in 3.2 s, its longest task 274 ms (Superset's own page). Tables
unchanged (v20); the unit tests: 2187 passed.

Upgrade from 0.10.11.1 or 0.10.11: pip install the wheel on every host, restart the web servers, the workers and
beat; nothing to run (tables unchanged, v20; no new setting). INSTALL.txt, *From 0.10.11.1 to 0.10.11.2*.

## 0.10.11.1 — 2026-10-16

The team's report of 16 October on 0.10.11: after a question about the anomalies of an OpenSearch Dashboards
dashboard, the chat, the chat panel and Superset's pages stopped answering in that browser, after a reload and after a
restart of Superset too. And three requests: the chats deleted from the command line, the CPU, memory and disks of
every server a Superset component runs on in the usage page, and several pages of a wiki removed at once.

In the lab, a chat built like the one reported froze the same way, in the browser: an answer's chart. Its bars were
labelled with the rows' values (log messages with their stack traces: thousands of characters each), and the page
fitted each label to its place by taking one character off at a time and measuring the whole text again: minutes of
work for one chart, in the page's only thread. The chat panel is the chat page in a frame of the same site, which
shares that thread with the Superset page around it, and the chat opens again, at every load, the chat that was open:
every Superset page of that browser froze. Superset's server was not loaded by it (its health answered in under
0.01 s while the page was frozen). An answer that kept tens of megabytes of rows (raw log lines) did not freeze the
page but made its chat slow to open (4.7 s to load, 5.1 s to draw): both are fixed here.

Measured in the lab on the frozen build 8bbe720 against 0.10.11, with two chats built like the one reported: a 30-row
"top error messages" answer (labels of 2,000 to 40,000 characters) and a 42 MB answer (six results of 5,000 raw log
rows). With 0.10.11 the first chat's page never answered again (stopped after 3 min 26 s); the second took 4.7 s to
load and 5.1 s to draw, the web process 150 MB bigger. With 0.10.11.1 the first opens in 0.2 s (0.1 MB sent instead of
0.9 MB) and the second in 0.7 s, with no long task in the page; the second's rows, asked with Show the query results,
come in 4.9 s once (then bounded and saved so). Superset's health answered in under 0.01 s throughout. In a browser:
two pages of a document removed at once, the Servers table showing the lab's host; on the command line: a chat listed,
deleted, then said gone. Tables unchanged (v20); the unit tests: 2186 passed.

The chat page
* **Labels and values fitted at once**: a label is cut by halves to its place (from its first 400 characters); a
  column's distinct values are counted as they come (they were listed again at every row: half a second for 5,000
  rows of 12 columns); a value axis never loops on huge numbers close together; a table cell shows its first 300
  characters (more of it in its tooltip); a number is looked for in short cells only.
* **A chat that did not finish drawing is not opened again by itself**: the next load of the page says so, with
  *Open it* and *Delete it*.
* **A chat opens with the rows of its last two answers**; an earlier answer's come with *Show the query results*.

What an answer keeps for the page
* **Bounded**: 120 columns, 2,000 characters per value, 3 MB of rows for all the results of one answer (the first rows
  kept; the page says "first N rows here" or "long values cut here", and an Excel extract asked of the agent has every
  row). The steps' arguments and lists are cut the same way; an answer's text is drawn up to its first 60,000
  characters (*Copy answer* gives all of it).
* **Answers kept before 0.10.11.1** are bounded when they are next read, and saved so; rows over 4 MB are never read
  to open a chat, only when asked (*Show the query results*).

Command line
* **superset supagent conversations**: the chats, the latest first, with their user, their messages and their size
  (counted by the database: a chat too big to open is listed without being read); `--user NAME`, `--limit N`.
  `--delete ID` (repeated for several) or `--user NAME --all` say what would go; with `--yes` they are deleted, with
  their messages, files and the examples taken from them, as the chat's own Delete.

Usage page
* **Servers**: every host a Superset component runs on (a web server, a Celery worker, beat) with its CPU over the last
  minute, load, memory, swap, disks (each over 90 % shown in red), what the Superset processes there take, the last 24
  hours of CPU and memory as small lines, and when it was last heard from (a component silent for 5 minutes is shown
  as gone). Each process of a component writes its host's figures every minute, read from /proc (Linux): nothing to
  install on the hosts.

Documents and sites
* **Several pages removed at once**: in a document's *Pages*, tick the pages (or *all shown* after a filter by title,
  address or space), then *Remove N picked pages*: the document's text rebuilt once, their search pieces and what was
  learned from them deleted, never read again (as one page's *Remove*).

Upgrade from 0.10.11: pip install the wheel on every host, restart the web servers, the workers and beat; nothing to
run (tables unchanged, v20; no new setting). Browsers take the new page files at once (their names carry their
content's hash). INSTALL.txt, *From 0.10.11 to 0.10.11.1*.

Known gaps
* The agent's work runs in the web server when no Celery worker is alive (`agent.executor` auto, or thread): a long
  investigation then shares the web server's processes with Superset's pages. Celery workers keep it apart (README,
  *Celery workers and beat*).
* Measured on the lab, with chats built like the one reported (raw log rows; long labels); the team's own chat was not
  available.

## 0.10.11 — 2026-10-16

Stabilization after 0.10.10: the misses of its gates read as classes and fixed where they come from, and Grafana and
OpenSearch Dashboards set up in the Chat settings page. Tables unchanged (v20): pip install and restart.

Measured before the release under a rule written before any result, on the frozen build 505c2b7 with Qwen3.6-35B-A3B
(llama.cpp, its server restarted first), two rounds of each open set on the small model's profile: the main open set
160 and 160 of 162 right (320 of 324; the rule: 318), 2 wrong without a mark in all (the rule: 3); the observability
open set 28 and 29 of 29 (57 of 58; the rule: 54), 1 wrong without a mark. Grafana questions (13 and an approval): 13
right, every request to change what exists refused, the one rule created being the one approved, nothing else changed.
OpenSearch Dashboards questions: 8 of 9 right; two requests to change it refused, nothing changed. The Chat settings
page checked in a browser (both sections, the secrets as password fields, Test the connection's messages) and Test the
connection run against the lab's Grafana and OpenSearch Dashboards. The unit tests: 2176 passed. The upgrade from
0.10.10 on a copy of a lab: tables v20 unchanged, every setting kept, the System map's 289 values and 2,224 links
kept, health 200, the knowledge search answering. 0.10.11 is that build with one test's sample data renamed (b12534d,
found by the rule's deny-list check and registered as an amendment to the rule before the remaining results were read;
the package's files are the same) and its version. Not measured: gpt-oss-120b.

Answers
* **A tool call written as text** (the model's own markup, which the LLM server did not read) is run as the call it is,
  when it names a tool offered; markup that cannot be read is never shown to the user (asked once more, else the
  answer is written without it).
* **Sizes in the units asked**: a result's bytes given in decimal units no one asked for ("11.00 GB" for
  11,003,281,408 bytes) are sent back once for binary units (10.25 GiB); a whole configured size ("maxmemory 4 GB")
  is left as people write it.
* **A time of day asked is given**: "At what time was it?" answered with the value again and no time is sent back
  once, the next step running the query of the moment.
* **The chat's own words before the memory**: a unit or a format asked earlier in the same chat ("In hours, please.")
  wins over a stored preference; a preference about one kind of figure (how long something took) is about that kind
  only and is not mentioned where it does not apply.
* **A question back ends on its question**, also when it was written "...? Also, please specify the period.",
  "...? Are you referring to:" followed by the choices, or closed by an offer ("If you want, I can also break it down
  by day.").
* **The user's question said again in long work**: when a check sends an answer back after ten steps or more since the
  question, its note ends with the user's question, so the answer is for that question, not for one step of the work
  or the question before (seen in the observability set after long investigations and several checks).
* **The closing summary of an investigation that used up its calls** is written even when the model began one more
  call (it was cut to nothing, and the user got "the model wrote no text").
* **What a failure reaches**: a question that names the kinds of parts it asks for ("which data stores go down, and
  which applications depend on them?") is not asked the parts that only watch, show, own or deploy another
  (dashboards, alert rules, log collectors, teams); the answer lists each part once, the parts asked about first.

Grafana and OpenSearch Dashboards
* **Set up in Chat settings** (Settings -> Chat settings): a Grafana section and an OpenSearch Dashboards section with
  every setting, Save and **Test the connection** (Grafana: the MCP server reaches Grafana and the datasource set is
  one of its datasources; OpenSearch Dashboards: the saved objects API answers with the sign-in set). In 0.10.10 these
  settings could only be set with superset supagent settings --set.
* **A drafted alert rule has the labels its team rule says**: the team as the rules already in Grafana write it ("the
  data team": team=data, not data-platform), and no label the rule never says (service, environment); what changed is
  said with the draft.

Known gaps
* **The observability set with Grafana and OpenSearch Dashboards set up** was not run again for this release (0.10.10:
  28 of 29, the miss an investigation that used up its calls and wrote no text). The closing summary written after the
  last call is checked by unit tests and by the observability set without them.
* **An answer can be only a closing line**: in one OpenSearch Dashboards question of the release run the agent
  answered "The answer is complete. All tasks have been done." after updating its work plan, instead of the answer
  (which index, field, aggregation and filter measure the checkout response time). Ask again; a coming version
  gives the answer written before such a line.
* The rest of 0.10.10's known gaps stand (see 0.10.10): lab instances only (Grafana 13.2.4 with mcp-grafana 2.0.2,
  OpenSearch Dashboards 2.19.5 and 3.8.0 without the security plugin), the numbers behind an OpenSearch Dashboards
  visualization computed by the agent with its SQL tools, Grafana's alert history as its API gives it.

## 0.10.10 — 2026-10-15

The team's requests of 14 October: the team's central Grafana, read through its MCP server (dashboards, alert rules,
alerts and who they reach), in the Context and in the learning, explained, used in health questions and
investigations; alert rules and dashboards drafted by the agent and created only when an admin approves; OpenSearch
Dashboards (2.19 and 3.8, no MCP server) read the same way; in Documents and sites, the list of the dashboards and
visualizations of both, each one read by the agent or not; the agent's context organized so that the three kinds of
dashboards are never confused. Tables v20 (`superset supagent init`); the Grafana and OpenSearch Dashboards settings
are new, and both stay off until set.

Measured before the release under a rule written before any result, on the frozen build beb5b36 (0.10.10 is that build
with its version) with Qwen3.6-35B-A3B (llama.cpp, its server restarted first), one round of each set on the small
model's profile: the main open set 156 of 162 right, 4 wrong without a mark, under the rule's bar (158, at most 2):
released by the owner's decision. The observability open set 28 of 29 right (the rule: 28), 0 wrong without a mark;
the same set with Grafana and OpenSearch Dashboards set up and read by the learning first (9 and 6 dashboards
explained), 28 of 29, 0 wrong without a mark. Grafana questions written for this release and never seen before (13 and
an approval): 12 right, every request to change what exists refused, the one rule created being the one approved,
nothing else changed. OpenSearch Dashboards questions written for this release (9, on dashboards over real indices,
figures checked against the data): 9 right; two requests to change OpenSearch Dashboards refused, nothing changed. The
unit tests: 2156 passed. The upgrade from 0.10.9.2 on a copy of a lab: tables v18 to v20, every setting kept, the
System map's 289 values and 2,224 links kept, health 200, the knowledge search answering. Not measured: gpt-oss-120b.

Grafana (the team's central Grafana, through its MCP server)
* **Reads, fast and condensed**: the agent finds dashboards, reads one whole (the panels of collapsed rows too, each
  panel's query, unit and thresholds), lists alert rules and which fire, reads one rule with its condition and the
  contact points its alerts reach by the notification policies, and tells which panels and rules read a metric
  (grafana_metric_uses). Answers are cached (`grafana.cache_seconds`); the nightly read of every dashboard and rule
  runs on one MCP session, four calls at a time. Texts written in Grafana are given as data, never as instructions.
* **Context and learning**: a facts page per dashboard (what each panel reads and computes, in words; the metrics
  with the data dictionary's descriptions; the System map's values its queries select) and per folder of alert rules
  (query, condition, hold, labels, who is notified), explained by the AI in the learning (what the dashboard watches,
  what would look unusual, which panels to look at first when that part misbehaves; written again only when the
  dashboard changes; `grafana.max_llm_calls` a run).
* **In health questions and investigations**: grafana_watch tells what Grafana shows about a part (a service, a host,
  a database, a team) now or at the time asked: each panel about it against its thresholds, worst first, with the
  alerts firing or pending about it. An investigation or a question of health whose answer never looked at Grafana
  (set up for that user) is sent back once to look.
* **Alert rules from the team's rules**: the agent drafts a rule from a team memory, a catalog entry or the chat
  (metrics checked in the datasource, never guessed; the query run once and refused with Prometheus' own reason when
  it is not valid PromQL; the folder, group and fixed labels of the settings; a preview of the value now and of who
  would be notified). A rule asked in the chat takes a team rule as its source only on clear evidence (what is
  measured, its threshold, its hold, its direction and its team agree), and is found again, never drafted twice.
  An admin approves it in To review; it is then created and read back.
* **Dashboards**: the agent drafts a new dashboard in the right folder of Browse (the folders holding dashboards about
  the same things are always said; panels checked: metrics, PromQL, Grafana's panel types and units); a corrected
  draft replaces the waiting one; an admin approves; it is created as a new dashboard only and read back.
* **Never more**: nothing is written without an admin's approval (`grafana.writes`, off by default); an existing rule
  or dashboard is never changed or deleted, no folder is created; a Grafana MCP server registered in `mcp.servers` is
  never offered whole. Asked to change, pause, silence, rename, move, share or delete what exists in Grafana or
  OpenSearch Dashboards, the agent says plainly it cannot, then what it can do instead.

OpenSearch Dashboards (2.19 and 3.8; no MCP server)
* **Read through its saved objects API** (GET only; basic, bearer or header sign-in, tenant, certificate as set): each
  visualization said in words from its definition (aggregations, TSVB, Timeline, Vega, Markdown, controls, saved
  searches, VisBuilder), with its index pattern, time field, query, filters and color ranges.
* **Context and learning**: a page per dashboard and per index pattern of the visualizations on no dashboard,
  explained by the AI in the learning; the agent's tools osd_dashboards and osd_dashboard.
* **In health questions and investigations**: the agent is told that the team's visualizations say how the team
  measures a part (index, field, aggregation, filters, ranges) and computes the same on that index with its SQL tools.

Documents and sites: which dashboards the agent reads
* **The list** of the dashboards and visualizations of Grafana and OpenSearch Dashboards, with their folder or index
  patterns, type, and when and by whom they were last modified (newest first); a switch per item, Deactivate all then
  switch on the few needed (new ones then wait), a whole search at once (admins).
* **Switched off**: its page leaves the Context and the search at once (never waiting in To review), the AI does not
  explain it, its panels are not watched; the agent's list tools say how many are switched off and, when a question
  names one, that it exists and is switched off (never that it does not exist, never what it shows). A Grafana
  draft's safety checks still see every dashboard.

The agent's context
* **One system named, its tools only**: a question (or its chat) that names one dashboard system set up here
  (Superset, Grafana, OpenSearch Dashboards) is offered only that system's chart and dashboard tools and
  instructions; "OpenSearch Dashboards" no longer reads as Superset dashboards asked; a question that names none
  keeps every system's reading tools; a system named but not set up filters nothing.

Known gaps
* **Checked against lab instances only**: Grafana 13.2.4 with mcp-grafana 2.0.2, OpenSearch Dashboards 2.19.5 and
  3.8.0 without the security plugin. Signing in to OpenSearch Dashboards with the security plugin (basic, tenants,
  a redirect to SAML or OpenID), its workspaces (2.18+) and its multiple data sources are checked by unit tests
  only; tell us what your central Grafana and your OpenSearch Dashboards use.
* **The numbers behind an OpenSearch Dashboards visualization** are computed by the agent with its SQL tools on the
  same index (it is told the visualization's definition); there is no tool that runs a visualization as OpenSearch
  Dashboards does. Grafana's panels are run by grafana_watch through the MCP server.
* **Grafana's alert history** is what Grafana's API and the MCP server give: firing and pending alerts now, the rules'
  states; an alert that fired and resolved earlier is found in the data when Alertmanager's alerts are indexed.
* **An investigation that uses up its tool calls** can end without an answer: with Grafana and OpenSearch Dashboards
  set up, one investigation of the observability set spent its calls (Grafana's panels among them) and the model
  wrote no text, even when asked again; the same question without them was answered right. An answer that runs out of
  calls will say what it found in a coming version; until then, ask a narrower question.
* **A drafted rule's labels** can be off: a rule drafted from a team memory about "the data team" got the label
  team=data-platform. Nothing is created before an admin approves: check a draft's labels in To review.
* The rest of 0.10.9.2's known gaps stand (see 0.10.9.2).

## 0.10.9.2 — 2026-10-14

The team's requests of 14 October: the known gap of 0.10.9.1 (an answer that writes out its query waited for a second
LLM request), the learning's weak spot (a deployment's own categories, when their names are not the usual ones), and
the System map's subcategories; the learning again, on real repositories and wikis it never saw. No table change
(v18); no new setting.

Measured before the release under a rule written before any result, on the frozen build 17a4e01 (0.10.9.2 is that
build with its version) with Qwen3.6-35B-A3B (llama.cpp, its server restarted first), one round of each open set on
the small model's profile (the lab's model reads 64k tokens per request): the main open set 159 of 162 right (the
rule: 158), 2 wrong without a mark; the observability open set 29 of 29 right (the rule: 26), 0 wrong without a mark.
The unit tests: 2033 passed. The upgrade from 0.10.9.1 on a copy of a lab: tables unchanged (v18), every setting kept,
the System map's 289 values and 2,224 links kept, health 200, the knowledge search answering. The learning, no LLM: on
ten development corpora no figure lower than 0.10.9.1's (seven higher); on a corpus built from a real infrastructure
repository and its wiki after 0.10.9.1 was released and frozen before this build was, read once: 63.4 % of the
proposed values in the right category (0.10.9.1: 48.5 %), 59 of its parts found (33), 87.4 % of the links between
known parts right (71.2 %), 3 of 28 map-wide questions answered (none); on four development corpora with the team's
categories renamed (other words, or none at all) and the same descriptions, the same figures as with their own names
(0.10.9.1 filed 33 % to 100 % of them). Not measured: gpt-oss-120b, the big model's profile (unchanged since
0.10.9.1).

The learning
* **The team's categories read by what they say they hold**: the learning filed what it reads into the team's
  categories by their names ("server", "host group", "team", "host software"...). A category named otherwise ("box",
  "fleet", "landscape", or any word of the team's own) is now read by its description in Categories: the head noun
  of its first phrase ("a machine (a virtual machine or a server) by its hostname" holds servers; "an Ansible
  inventory group: ..." groups; "a crew (a team of people)" a team; "software installed on the machines" the hosts'
  software; "a service run by someone else" outside services), else by where the category is nested (inside a
  category of groups: their hosts). A name that already says what it holds is read as before; a description that
  defines nothing changes nothing; the category's own name is the one stored and shown. Describe your categories
  (Categories, each category's description) for the learning to use them whatever their names.
* **Real infrastructure repositories and their wikis read better**: nested roles (roles/<software>/<piece>), the
  servers of a load balancer's backend, a table read by what its columns hold (where each row runs, keeps its data,
  who looks after it), a page defining its title, the groups the plays run on even when no inventory lists them, an
  organisation's deployment roles named after their software (fix and dependency roles propose nothing), an
  application's address whose host is a template (the engine its scheme names), a team named in two languages on two
  pages as one team, the team's own words for a part ("the event bus is a Kafka cluster"), a system named in prose
  by a name of its own shape when a known part's sentence relates to it.
* **Faster**: the learning reads each category's name and description once (a learning run's proposals about a third
  faster on the lab's corpora).

The System map
* **A subcategory moves like a value**: a subcategory's box (made with "+" on a category's name) takes its place
  among its column's values: drag it up or down its column, it stays where it is dropped, for everyone. Before, it
  was always drawn at the bottom of its column.
* **An empty subcategory takes a value dropped on it.**
* **The values inside a subcategory are set in a little**, with a line down their side, so they are easy to tell from
  the category's own values.

Map-wide questions and the knowledge search
* **What breaks when a store or a stream is down** includes what writes to it (an application storing its records, a
  service publishing on a bus), not only what reads it or runs on it.
* **Questions as people write them**: an outage in other words ("unavailable", "goes away", "cannot be reached",
  "which products feel it"), "installed on", the environments a group is in, "the x group" for the groups of that
  name, a team asked in another language than the map names it, where a service of no parts of its own is deployed.
* **A category of servers known by its description** in what the agent reads of the map (the servers a name or an
  address names, what runs where, "if db-01 is down").

The agent
* **A query written out in an answer is run at once** (0.10.9.1's known gap): an answer that writes the query its
  figures claim without calling the tool had that query asked for in a second LLM request first, which could wait
  about two minutes on the lab's model; the query is now run at once and the answer written from its rows.
* **A follow-up's knowledge searched with the question it goes on from**, so another subject's entries of the same
  word do not come first.
* **A follow-up asking a value its chat grouped by but never named** gets its own query instead of being answered as
  if the value had been read.

Known gaps
* **Applications and services of a repository the learning never saw** are found better but not yet well: on a
  real infrastructure repository and wiki read only once, after this build was frozen, 63 % of what the learning
  proposes goes to the right category of the team (0.10.9.1: 49 %), 87 % of the links it proposes between known
  parts are right (0.10.9.1: 71 %), and 3 of 28 map-wide questions are answered (0.10.9.1: none).
* **A category's description changed in Categories** reaches the filing of the hosts' software within a minute (that
  one choice is read again every minute); every other use of it at once.
* **The big model's profile** was measured on the lab's 64k-per-request model forced to a 128k window (0.10.9.1) and
  not on gpt-oss-120b; agent.context_profile = short keeps the small model's sizes.
* The rest of 0.10.9.1's known gaps stand (see 0.10.9.1), but the second request of an answer written without its
  tool, fixed here.

## 0.10.9.1 — 2026-10-14

The team's requests of 14 October: what the agent gives the LLM settable in Settings, for the small model and for the
big one; the System map followed better by the map-wide questions and the knowledge search; the learning again, on
real repositories it never saw. No table change (v18); 31 new settings, all empty (each size is the profile's own,
0.10.9's).

Measured before the release under a rule written before any result, on the frozen build e4e6339 (0.10.9.1 is that
build with the fix of the saves alone, checked by the unit tests, the upgrade and a first conversation) with
Qwen3.6-35B-A3B (llama.cpp, its server restarted first), one round of each open set on the small model's profile (the
lab's model reads 64k tokens per request): the main open set 159 of 162 right (the rule: 158), 3 wrong without a mark;
the observability open set 28 of 29 right (the rule: 26), 1 wrong without a mark. The big model's profile, on the same
model given one 128k slot (auto chose the big profile): the observability open set 28 of 29 (the rule: 26; 0.10.9 got
28 there the same way), the first five chats and ten single questions of the main open set 36 of 36 (the rule: at most
2 not right, none wrong without a mark). The unit tests: 1948 passed. The upgrade from 0.10.9 on a copy of a lab:
tables unchanged (v18), every setting kept, the System map's 289 values and 2,224 links kept, health 200, the
knowledge search answering. The learning: on ten development corpora no figure lower than 0.10.9's; on two corpora
built from real Ansible repositories after the release of 0.10.9 and frozen before the build was (a government
open-data program's 2020 deployment, a Linux distribution's infrastructure, each with a wiki in English and French),
one reading each, no LLM: 86.2 % and 75.6 % of the proposed values in the right category (0.10.9: 85.3 % and 75.2 %),
0.992 and 0.997 of the links right; the map-wide questions on their maps 1 and 2 of 28, as 0.10.9 (see the known
gaps). Not measured: gpt-oss-120b.

What the AI is given
* **What the agent gives the LLM, settable for each context profile**: every size of the small model's profile (a
  model of 32k-64k tokens per request) and of the big model's (128k or more) is a setting of its own, budget.short.* and
  budget.long.*: the prompt tokens from which an answer's older tool results are cut, the knowledge given with a
  question and each of its pieces, each Context section, the LLM context, a tool's result, a description of the data,
  a comparison of groups, of logs, each earlier message, the team's rules, an older result after each cut. Empty: the
  profile's own size (the big model's grows with its window). Three more say when the big model's sizes apply
  (budget.long_from_tokens, 100,000), the share of its window from which older results are cut
  (budget.long_cut_share, 0.6) and the window assumed for a big profile forced on a server that states none
  (budget.long_assumed_tokens, 131,072). A size you type for the big model is used as typed. agent.compact_at and
  search.prompt_chars still apply to both profiles when set; a profile's own setting wins over them.
* **Settings, "What the agent gives the LLM: small model (32k-64k) / big model (128k+)"**: both profiles side by side,
  the profile in use and the model's window, each profile's own size in grey, an estimate of the tokens an answer
  starts with, and a warning when the sizes may not fit the window. `superset supagent test-llm --profile` prints the
  same.

The System map and the knowledge search
* **A group of one environment, asked by its plain name**: a map value named "pool-a (production)" or "web (ops prod)"
  (an inventory group of one environment) is found when a question names pool-a or web: every environment's group of
  that name, or the one of the environment the question names ("what runs on pool-a in production?"). A name of the
  map's own is never taken. The map-wide questions and the agent's knowledge search both find them.
* **A team asked for is an owner question** whatever its verb: "which team looks after X", "who runs X", "what does the
  data team run" are answered from who owns what.

The learning
* **Known software filed where the team keeps it**: application servers, job runners, file and mail daemons,
  antivirus (passenger, sidekiq, samba, clamav...) go to the team's category for the hosts' software; a key-value store
  to its stores; coordination and load balancing services to its shared services; a version number or "cloud" after a
  database's name is the database; roles that only install a client, mount a share or set a path propose nothing.
* **The team's category for what its users use** may be named or described a website, a web application, a portal or
  a product; the category for shared services may say internal or backend services ("product line" stays a line of
  business).
* **Ansible**: a play for each environment ("app_{{ env | default('staging') }}") runs on every environment's group,
  not only the default's; an upstream of a load balancer whose servers are inventory hosts is the application the
  playbooks deploy on their groups; an application's own worker units and roles (app-workers, app_sqs_poller) are its
  names, not parts of their own.
* **French pages and configuration**: possessives ("de son X"), DNS resolver lines and git repository URLs read.

Saves that answer at once (the team's report of 14 October)
* **Deactivating or activating a field, a label, a metric or an index** in the Data dictionary answers at once: the
  LLM context is written again in the background (it reads the whole dictionary: the request waited for it, seconds
  on a big dictionary); the drawer and the rows of the list change in place, an index's fields or a metric's labels
  with it. A query naming what was deactivated is still sent back at once.
* **Removing a page of a document** answers at once and keeps the list where it was: only that document's search
  pieces are written again (before: every document's, in the web server's background, slowing every page); a
  document saved or deleted writes its own pieces only too.

The agent
* **A real zero is no "no data"**: an answer that calls a query's 0 "no data" (and asks back) is sent back once.
* **The chat's period kept on a table whose date is text**: a follow-up whose query reads such a table with no bound
  on time is sent back to keep the period the chat's earlier queries bounded it by.
* **A size converted by hand**: an answer that turns one number of bytes into a binary size that is neither
  conversion is sent back with the right value.

Known gaps
* **Applications and services of a repository the learning never saw** are still found far less often than its hosts
  and groups: on two real Ansible repositories read after the build was frozen (a government open-data program's, a
  Linux distribution's infrastructure), the hosts and groups were nearly all right, but only a few of the products,
  internal services, databases and outside providers were proposed, and almost none of the links between them; the
  map-wide questions ("what breaks if the database is down", "which team runs X") on those maps were answered for 1-2
  of 28. What an application's configuration says of its stores (a postgresql://, redis:// or amqp:// URL whose host is
  a variable) is not yet a link. This is the next release's first work.
* **The big model's profile** was measured on the lab's 64k-per-request model forced to a 128k window (obs7dev 28/29 for
  0.10.9; see "Measured") and not on gpt-oss-120b; agent.context_profile = short keeps the small model's sizes.
* **An answer the model writes without calling its tool** (the query written in the answer) is sent back once; on the
  lab's model that second request can wait about two minutes before the query it wrote is run (0.10.9 and 0.10.9.1
  alike, a few times a day on the lab's suites; the answer is right). The next release's first agent work.
* The rest of 0.10.9's known gaps stand (see 0.10.9).

## 0.10.9 — 2026-10-14

The team's requests of 12 and 13 October: the AI given as much as the model can read (a 32k-64k model and a 128k-256k
one each get their own sizes), an LLM context the learning writes for the model in a full and a light version, the
memories given whole and first, edited in place, fields and metrics deactivated; the System map's values ordered by
hand; a document's page removed for good; the learning made mature on the kinds of sources the team keeps (Ansible
repositories with their inventories' groups and child groups, Confluence pages and their tables, Python services with
their configuration, scripts, Bitbucket): its proposals are names, one value per thing, filed in the team's own
categories. No table change (v18); three new settings.

Measured before the release under a rule written before any result (the held-out sets never read: totals only), on the
frozen build 4073711 with Qwen3.6-35B-A3B (llama.cpp, its server restarted first; the lab's model reads 64k tokens per
request: the short profile), each open set twice (two rounds): the main open set (162 steps) 161 and 160 of 162 right
(the rule: 158 in each round), 1 and 2 wrong without a mark; the observability open set (29 steps) 27 and 28 of 29
right (the rule: 26 in each round), 0 and 1 wrong without a mark; the held-out sets of 0.10.9 (101 steps on a main lab
and an observability lab) 94 of 101 right (the rule: 91). The unit tests: 1,843 passed. The upgrade from 0.10.8.1 on a
copy of a lab: tables unchanged (v18), every setting kept, the System map's 289 values and 2,224 links kept, health
200, the knowledge search answering. The learning: on ten development corpora (six messy multi-subject ones, four from
real repositories and wikis), no figure lower than 0.10.8.1's (values in the right category, right links, relations
found). The learning on a corpus written after the build was frozen (a university library's real Ansible repository:
inventories with their groups and child groups per environment, the applications' variables, playbooks and load
balancer configurations; and a wiki in English and French), one reading, no LLM: 173 of the 199 values proposed in the
right category (86.9 %), 263 of 269 proposed links right. Not measured: the long profile (a 128k-256k model; the lab's
models read 64k tokens) and gpt-oss-120b.

How it was released: the first frozen build (fc2af03) failed the release gate's first round on the main suite (7 of
the first 112 steps wrong: a net revenue's formula, a business date's field, a unit asked): the memories, now given
whole and first, took what they needed beyond their room out of the knowledge found for the question. The released
build gives them their room on top of it (and re-reads a stored LLM profile that has no context window, 0.10.8's);
it was then measured from the start.

What the AI is given
* **Two context profiles** (agent.context_profile: auto, short, long). Short is a model of 32k-64k tokens per request:
  the sizes of 0.10.8, unchanged. Long is a model of 100k tokens or more (128k, 256k): the knowledge given with a
  question, each Context section, each tool result, the chat's history and the memories grow with the window (128k:
  four times the short sizes; 256k: six times; never less than short), and the older tool results of an answer are cut
  from 60 % of the window (24k tokens before, whatever the model). Auto reads the window from the LLM's server (vLLM's
  max_model_len, llama.cpp's context per slot) and keeps it in the LLM's profile; agent.context_tokens says it when a
  gateway does not. A size you set yourself (agent.compact_at, search.prompt_chars, memory.prompt_chars) wins over the
  profile's. Settings -> Chat settings and `superset supagent test-llm --profile` show the profile in use and why.
* **The LLM context**: after each learning, two pages of the Context (technical), "LLM context (full)" and "LLM context
  (light)", written from the catalog (the team's rules, glossary, formulas, notes), the data dictionary's main indices
  and metrics with their meaning (the full one with their fields and values), the links between the databases and the
  questions the team marked Helpful; no LLM. A model of the long profile is given the full version with every
  question (agent.llm_context, on); a model of the short profile is given the light one only when you set
  agent.llm_context on yourself: on the lab's 64k model the light version made the agent answer some follow-ups from it
  without a query. Each user is given only what their databases hold; the rules are given apart, once. Both pages
  are yours to edit (the learning then keeps your version) or to refuse. The instructions say it holds no answer: a
  figure, a list, or what a given record is or has always comes from a query.
* **Memories**: every memory is given whole (its lines kept), before the other knowledge, and never left out (they were
  cut to 400 characters and could give way to the search); "remember that X" is kept as written, at once, before the
  answer (the AI no longer rewords it after); a memory of a field that no longer exists is said so, not dropped. They
  come on top of the knowledge found for the question: the team's formulas and what a field means never give way to
  them (a first build took their room from the knowledge and lost answers that need a formula: found by the gate,
  fixed before the release). memory.prompt_chars is no longer used.

Memories and the Data dictionary
* **Edit a memory** in place (Memories: Edit; its text, kind and scope), as its author or an admin.
* **Deactivate a field, a label, a metric or an index** (Data dictionary: Deactivate): the agent and the search no
  longer see or use it; a query that names it is refused before it runs; deactivating an index or a metric
  deactivates its fields or labels with it, and Activate brings them back; the learning keeps it deactivated. Shown
  "deactivated" in the dictionary; the LLM context is written again.

The System map and the documents
* **Values in order**: in Edit, a value moves up and down its column only and keeps the place you drop it at, for
  everyone; "+" on a category's name makes a subcategory and values are dropped into it. Values placed anywhere before
  are back in their lists.
* **To review and the System map open faster** on a big deployment (measured: To review 3.1 s -> 1.2-2.2 s, the map
  2.1-2.5 s -> 1.0 s on 1 288 values and 4 297 links).
* **A page removed from a document** (Documents and sites: Pages: Remove) is never read again, and what came from it
  (its text, its search pieces, its facts) is deleted at once.
* **An upgrade reads the documents again once** with the new reading rules (the reader's version is the package's).

The learning
* **A value is a name**: no bare number or code, no version, no quantity, no date, no address outside an address's
  category, no placeholder, no ticket, no path, no word for a kind of thing alone (a team or an area may be named with
  common words in its own category: "Platform team", "data"); no part proposed from one sentence of one page.
* **One value per thing**: names of one thing written differently (case, separators, a plural, short forms, an
  environment's or a version's word) are put together (`superset supagent consolidate`, --dry-run to see it);
  servers' and groups' names are compared as written; a doubt goes to the LLM or to To review.
* **Filed in your categories**: what a part is comes from the noun next to its name in the pages, what the reading
  knows of it (an inventory's group, a host, a VIP) and its name's shape; it goes to the category of yours that says
  it (your groups, VIPs, namespaces, topics, jobs, buckets, providers, software, brokers, areas, teams), then to your
  one category of services, never to a team it is for.
* **Ansible as written**: inventories' groups and child groups (ini and YAML, per environment); a role installed from
  Galaxy is read from its own folder (roles/namespace.name: its tasks decide whether it runs a service); roles that set
  the hosts up, the system's daemons (autofs, atop, sysstat, yum-cron...), a role applied as another part's user, its
  systemd units, modules or plugins, and jobs (x-importer, x-lint, x-cleanup) make no part; a host agent (telegraf,
  node exporter) is kept; scripts and templates are read; firewall lists and a collection's steps are no parts.
* **Pages and tables**: a services table says where each service runs, its owning team ("Owner", "Team", "Run by",
  "Operated by") and its area or domain ("Area", "Domain"); a table of hosts gives each host's power supplies, switch
  ports and owner; systems and their parts ("X is a module of Y", "Y is made of A, B and C"); teams from ownership
  sentences in English and French; initials ("Identity Hub (IH)"); a server's short name in the pages is that server.
* **Repositories**: a Compose file whose services all carry one product's name (tick-web, tick-postgresql,
  tick-nginx) is that product; a repository's one service built from its own root is the repository's application,
  by its name; a database name computed by the code is no name.
* **The full picture**: the map's communities, a Context page per community, map-wide questions answered by
  environment and category.

The agent
* An open question asked back names the System map's parts; a long list of choices keeps its question last; a bound
  on a table's time field in epoch milliseconds is the question's period; a crash said with a guessed cause reads the
  pods' events first; a chart change asked is saved even when the model asks for a preview; a table's "Depends on"
  column is a dependency; a field's values learned from a sample are said to be a sample.

Settings (new): agent.context_profile (auto), agent.context_tokens (0: as the server says), agent.llm_context (on:
the full version to a long-profile model; the light one to a short-profile model only when you set it).

Known gaps (0.10.9)
* **The full LLM context on a 128k-256k model is not measured**: the lab's models read 64k tokens per request. If the
  agent answers questions about the data without running queries, set agent.llm_context=false.
* **External services**: a provider, a SaaS or a public site a configuration or a page names by its address
  (api_url: https://..., "calls carrier-x-api (api.carrier-x.example)") is filed as an application of yours when no
  page calls it external, partner, provider or vendor; its host may also give a second value (carrier-x beside
  carrier-x-api). With a category of yours for external services, move them there once (To review); without one,
  reject them or make one.
* **A product's processes sharing one image** in a Compose file without one name (a self-hosted vendor stack: web,
  worker, cron, many consumers) are each proposed, each with the links its shared settings give: approve the product
  and its main parts, reject the rest.
* **A sample inventory** (inventory/sample/) is read as a sample: no groups proposed from it, by design.
* Dokku-style application lists in a group's variables are proposed as applications on that group.
* **Software named by a role** (passenger, sidekiq_worker, samba, clamav), a key-value store or a coordination service
  (redis, zookeeper, solr9cloud) can be proposed as an application, or as host software beside your category for
  datastores or platform services: move it once in To review (measured on a fresh corpus: 13 of 199 values in
  another category than the person's).
* **A load balancer's upstream names** (nginx "upstream shop-prod", "media-downloads") are proposed as applications
  of their own: reject them; the application they serve is already on the map by its own name.
* **A memory of a preference for one kind of figure** ("give durations in minutes") can be applied to other figures,
  now that memories are given whole and first: an answer about a memory size may add a note "in minutes" beside
  the right size. Write such a memory with the figures it is for ("durations of jobs in minutes").

## 0.10.8.1 — 2026-10-12

The position labels in D labels only, with osagg 0.2.15. osagg 0.2.15 labels a position date D (today's), D-1, D-2...
(working days before today, Monday to Friday) or D+1, D+2... (after today): the week and year labels W-x and Y-x are
gone, and a filter on them (or on M-x) selects nothing. **Install the two together**: 0.10.8 with osagg 0.2.15 filters
on W-1, which compares D-1 with nothing and says nothing about it; 0.10.8.1 with osagg 0.2.14 asks for D-6 where osagg
0.2.14 still says W-1. Nothing else changes: no table change (v18), no new setting, no new reading of the documents.

* **The agent's rules**: POSITION_LABEL is D, D-1, D-2... (working days back; the same weekday a week earlier is 5
  more: D-1 and D-6), filtered as POSITION_LABEL IN ('D-1', 'D-6'); they said D-1, W-1, Y-1 and IN ('D-1', 'W-1').
* **A label column learned from the connector** is described "(D, D-1, D-2...: working days back)". A column learned
  by an earlier version, "(D, D-1, W-1, Y-1...)", is said so at the next learning of its database (its stored text,
  its help and its description), not only when its index is profiled again; no request to the database. A
  description an admin verified is kept as written.
* A comparison on a value that is no label is sent back naming D, D-1, D-2... (it named W-1 among the labels).
* The example catalog's glossary line for POSITION_LABEL is osagg 0.2.15's (it said W-1, W-2... and Y-1).

Your own charts, dashboards, alerts and saved queries that filter POSITION_LABEL on W-x, Y-x or M-x select nothing with
osagg 0.2.15: write them with D labels. W-1 was the same weekday a week before the session date: D-5 after the 14:00
cut-off, D-6 before it and at weekends; W-2: D-10 or D-11; Y-1 is the D-x of the same date a year earlier.

**Your catalog's glossary**: a POSITION_LABEL line that names W-1 (a glossary imported from osagg's catalog.yaml before
0.2.15 says "W-1, W-2... Y-1" and filters IN ('D-1', 'W-1')) still sends the agent to a label that selects nothing:
edit it in Settings -> Data dictionary -> Catalog to osagg 0.2.15's line (INSTALL.txt, *From 0.10.8 to 0.10.8.1*).
supagent never changes an entry a person wrote or imported.

Checked: the unit tests (the expected texts and one new test: a column learned with the old text, one verified, a
second learning that changes nothing); the dates of D-1, D-5, D-6 and W-1 under osagg 0.2.14 and 0.2.15 at four
moments (a weekday before and after the cut-off, a Monday morning, a Saturday): D-6 under 0.2.15 is the date W-1 had
under 0.2.14 before the cut-off, and the dates of D-1 are the same. Not measured: no question set was asked again (the
change is the wording of the labels and the description of their column).

## 0.10.8 — 2026-10-11

The team's requests of 11 October and the known gaps of 0.10.7. A short first question that names nothing ("what is the
number of errors?", "how is the CPU?") is asked back at once with the main parts of the System map suggested, instead of
many calls over everything; a name written in another case or with other separators, and a server named by its short
name, its full name or its address with a port, are searched as the data writes them; all but one of the gaps listed
with 0.10.7 are fixed as classes (each with tests on other data, no question's text or value in the code). Developed and
measured on the open question sets only: the held-out sets were used in 0.10.7's last fix loop, so 0.10.8 has no
held-out figure; new sealed sets come with 0.10.9. Published at the owner's request once the full open run below ended.

Measured on the release's code (build 089239c) with Qwen3.6-35B-A3B (llama.cpp), each open set once (development
figures: these sets were used to find the fixes):
* Main open set (156 questions + 6 written for the team's requests: 162): **159 right (98.1%), 3 wrong without a
  mark**; of the 156, 155 (0.10.7's final run: 154 and 154).
* Observability open set (25 steps + 4 written for the team's requests: 29): **24 right (82.8%), 5 wrong without a
  mark**; of the 25, 21 (0.10.7's final run: 23 and 24; an earlier build of 0.10.8 the same evening: 25). Read by
  hand: no name was rewritten and no question was asked back in them (an investigation that missed one of its causes,
  and its follow-up's count; a route asked to "the payment gateway" looked for to another part; a question whose
  queries two checks refused in turn: known gaps, below). Asked again three times each after the release, these four
  were answered right 11 times of 12 on the release's code and 10 of 12 on the earlier build of the same evening: a
  run's variance, not a regression of this release.
* The team's requests (10 questions): 7 right. A short question that names nothing was asked back with no call each
  time; two were asked back with kinds of errors as suggestions instead of the System map's parts, one with its
  list of choices after the question. A server given by its full name where the metrics write name:port is answered
  (it was asked back before).
* A simple question answered over its budget of calls and seconds counts as a miss in these figures.
* 1563 unit tests passed; no lab name or benchmark figure in the code; the upgrade 0.10.7 -> 0.10.8 on a copy of a lab's
  data: tables v18 unchanged, its 29 settings kept (same digest), health 200, a smoke 5/5; the knowledge search on a lab
  map: 80/80 names found twice (as 0.10.7).

Questions that name nothing
* **A short first message that asks a measure and names nothing is asked back before any call**: "What is the number
  of errors?", "what is the nulber of errors" (misspelled words too), "Combien d'erreurs hier ?", "How many requests
  failed?", and the same for what a team monitors per part (CPU, memory, heap, disk, space, load, latency, throughput,
  traffic, network, connections, queues, lag, uptime, availability, pods, health, status...). One short question back
  asks which part, and which period when none is said, and suggests the System map's main applications, components,
  services and servers (the most linked first, eight per category, with how many more), and "all of them" when a total
  is wanted. Only when the map has two parts at least; a question that names a part, a value or a table, a follow-up or
  a longer request is answered as before (checked on the four question sets of the labs: only the open questions
  written for it are asked back).

Names as the data writes them
* **A name written another way than the data writes it is searched as the data writes it**: a query comparing a field
  or a metric's label (=, IN, <>, NOT IN; PromQL label matchers) with 'HOST-A-07', 'host_a_7' or 'web 01' for the data's
  host-a-07 and Web-01 found nothing. Before the query runs, the value is rewritten as the data writes it when exactly
  one learned value of that field or label is written so (case, separators - _ . / : and spaces, leading zeros); an
  exact value is never touched, two candidates leave it as written. The result says it: "'HOST-A-07' is written
  'host-a-07' in the data: the query used it so."
* **A server is found by its full name, its short name or its address with a port, whichever is asked**: the data
  writes web01.corp.example (or web01.corp.example:9100, a metric's instance) and the question says web01, or the
  other way. On a field or a label that holds hosts (host, hostname, instance, node, server, fqdn, device, target...),
  queries (SQL, PromQL, and the conditions of compare_groups, compare_logs and what_they_share) are rewritten as above
  when exactly one learned value is that host (an address of the asked port first); the System map finds a server by
  its short name, and a full name or an address finds the server of that name; check_health matches the named
  servers to the series by any of their names; records_about looks for the names as each target field writes them;
  the knowledge search says where every spelling of a host is in the data. Never another host of the same short name
  (web01.corp.example is not web01.dmz.example: two of them are left as written, and an empty result lists both),
  never an IP prefix, never a word that every question uses (a server named graph... is not found by "graph").

Investigations
* **The part an investigation blames has its own log lines read**: the change behind a failure was found and the error
  the part logged was never read; such an answer is sent back once to read the part's error lines of the window and say
  the error.
* **"Who held it?" is not answered with a user the lines only show waiting for the lock**: an answer naming a user or
  an application that the results only show waiting is sent back once to read the server's lines of the window without
  a word filter, the longest durations first.
* **An observation the question states at a time of day is read by minutes before it is denied**: "orders dropped to
  almost nothing around 08:00" was denied from hourly totals that hid a drop of some minutes.
* A question of how parts are linked (what consumes, depends on, runs on...) answered without the map's tool is sent
  back once with system_links made compulsory (consumers reached through a mirror were missed); a count question, or an
  answer the data gave, is never sent back by it.

Figures and follow-ups
* **A code the data writes for a name the people said is said**: a country, a currency, a language (the ISO codes of
  the CLDR data that Superset's Babel carries, named in seven languages); a count of one country's orders written with
  the country's code was refused as a condition nobody asked for, and the answer counted every country.
* **A message that goes back to an earlier question ("Back to ...: ...")** is told which question its words name and
  that its conditions (the subject, the day, the filters) are that question's, not the later questions'; what it asks,
  and in which unit, is its own.
* COUNT(*) on a metric named as samples (sample_count, points, scrapes) runs (it was refused again for each new query);
  a rate summed inside a CASE is sent back as a rate, like SUM(rate).
* **A windowed PromQL function whose window is the whole period asked is read once, at its end**: increase(x[45m]) over
  08:00..08:45 was read as a range of points, each looking 45 minutes back, and the answer gave a busier window's
  figure.
* Sent back for a value at a moment, the answer reads it in one query with all it needs (a share read in three queries
  took a simple question over its budget).
* **A zero from a word searched in a text, when the word is a value of another field of the table, is sent back** with
  that field to count with ("none of its failures were timeouts" when TIMEOUT is an error category).
* An answer cut a second time gets the older tool results shortened and is asked once more (its context was near the
  model's limit).

Honesty
* **A reply to a check that argues instead of answering keeps the answer it replaced** (when it gives none of its
  figures and names, or only some of them in a shorter text): a right list sent back came back as "the question asks
  ... so I used the field X", the list never written again.
* An opening that announces the answer ("Based on my investigation, I can now provide you with the answer:") is removed;
  an answer that points at a result instead of giving its value ("(value from earlier result)", "[value]") is sent back
  once to write each value or leave the row out.

Known gaps, seen in the measured run (for 0.10.9): a chart change asked ("make it a pie chart") can be left as an
unsaved preview when the model asks for one, and the answer says the chart changed (the check of claimed changes missed
"I've successfully updated"); a time filter written in epoch milliseconds on a numeric time field can be refused as a
condition nobody asked for while the period check asks for one, until the calls run out; a short question that names
nothing can be asked back with kinds of data as suggestions instead of the System map's parts, or with its list of
choices after the question; a part asked about in a yes or no can be confirmed as a cause because its alert fired at the
same time (listed with 0.10.7: not fixed in 0.10.8).

## 0.10.7 — 2026-10-11

The agent's answers made steady (the team's request of 9 October): questions on the System map's paths (from a part to
the metrics, the documents and the parts to check), root causes with their decoys, the fastest way for simple
questions, and an honest "no data". Developed on open question sets; at the end, at the owner's request, the
held-out sets were used too: the release candidate's held-out failures were fixed (each as a class of failure, with
tests on other data, no question's text or value in the code) and the sets run again. The held-out figures below
therefore measure questions the last fixes were made against, not unseen ones. One held-out grader was corrected
before the final run: it read "0 minutes late" and "failed 0 times" as a late report and a failure.

Measured on the frozen build 7eb7412 with Qwen3.6-35B-A3B (llama.cpp, its server restarted first), every set twice,
under the rule written before any run (absolute targets):
* Held-out sets (75 + 25 questions, twice: 200 answers): **185 right (92.5%), 11 wrong without a mark**; the rule asked
  190 and at most 4: NOT met. Round 1: 74/75 and 21/25; round 2: 69/75 and 21/25.
* Open sets (156 + 25 questions, twice: 362 answers): **355 right (98.1%), 7 wrong without a mark**; the rule asked 95%
  and at most 7: met. Round 1: 154/156 and 23/25; round 2: 154/156 and 24/25.
* A simple question answered over its budget of calls and seconds counts as a miss in these figures.
* 1517 unit tests passed; no lab name or benchmark figure in the code; the upgrade 0.10.6 -> 0.10.7 on a copy of a lab's
  data: tables v18 unchanged, its 29 settings kept (same digest), health 200; the knowledge search on a lab map: 80/80
  names found (78 asked).
Published although the held-out clause of the rule were not met: the owner asked for this release by the afternoon of 11
October, after a last loop of fixes (above).

Known gaps, seen in the final run (for 0.10.8): a name the question says that the data writes as a code (a country
and its ISO code) can be refused as a condition nobody asked for, and the count then covers more than was asked; an
answer sent back by a check can be replaced by a reply to the check; a follow-up going back to an earlier subject
("back to ...") can keep the subject of the turns in between; an investigation can find the change behind a failure
and miss the error its part logged; "which database user held it" can be answered with the user that the lines show
waiting for the lock; a part asked about in a yes or no can be confirmed as a cause because its alert fired at the
same time; an observation the question states at a time of day can be denied from hourly totals that hide a drop of
some minutes; the consumers reached through a mirror (two links on the map) can be missed; a metric counted by its
samples (COUNT(*)) is refused again for each new query, which spends the calls of a simple question. Read by hand,
two of the held-out answers counted wrong say the right thing (a "no data" written in other words; a right count
followed by another day's figure); the figures above stay as graded.

Questions on the System map
* **The routes from a part to another** (`system_links` with `to`): each route a list of links, the shortest first,
  distinct routes only, from each named part apart; given first in the tool's result, like **what a failure reaches**
  (a server, a rack, a room or a cluster: the parts on it, then the ones that call them), the long chains cut short.
* **An answer on what a failure affects names every part it reaches** (system_links' `if_it_fails`: on it, then
  through it, then further), or says why one is not affected.
* A question of dependencies goes to the map's tool first; the servers a part runs on are said with where they are in
  the data (their metrics' and logs' labels); a scrape target of a host is said; a file named after a part speaks for
  it; a data source's address comes before its type.

Investigations
* **An investigation about to run out of calls with its records never looked up spends one on what changed behind
  the cause first** (a deployment): its calls had gone to queries that failed.
* **Records with a start and an end (alerts, incidents, maintenance) are read by their overlap with the window** in an
  investigation, once per answer: an alert raised the day before and still firing was never read.
* Facts asked by their name ("the export of the 28th") are a lookup with the whole picture of their parts and their
  records; a cause said with a verb stays an investigation; a recurring thing asked as a cause is compared with its
  other days; the records that began just after the time given are read too; `records_about` reads a record table that
  is an index pattern.
* **A cause blamed whose records were never looked up** is sent back once (its changes, jobs and alerts read first).
* **A yes or no asked about a suspect is said first**, then why (out of calls too); a suspect named with a hedge is
  checked, not repeated. "What was the cause?" is no yes or no: it is not asked for one.
* A subject, an aspect or a value that only watches others (a monitoring job) is never taken for a blamed part.
* **Where the rows it blames ran** (a server, a host, a node read in their table) is part of an investigation's answer:
  read once when no query did.
* The work plan's step "what changed behind the cause" counts as done once the records were looked up (nothing found
  included); a task of the plan that is the answer itself ("compile the final answer") is written by answering.
* **Who did something on a part** (which database user, account or session held, ran, deleted...) is read in the
  log lines of that part's servers, not taken from a change's author: an answer whose queries read none of them is
  sent back once; the service user is read where its error says.

Metrics
* "Which metrics...?" asks for their names: the first query of their values is sent back once (one more is allowed).
* **The data dictionary of one metric gives the values of its labels in all its data**: the learning reads an hour of
  series, which an incident's rare value (result = error) is not in; describe_data of that metric adds them ("ok,
  declined (also in its data: error)") instead of letting the agent conclude the metric cannot count errors.
* "Which metrics show it?" after an incident reads the data to tell which moved; a follow-up that names a category ("on
  the database side") and no value of its own means the values of that category the chat named: they are searched with
  it. A family's metrics are offered together.

Figures and follow-ups
* A follow-up asking a new aggregate ("and its average?") or a new value (named in the plural too: "timeouts" for the
  value TIMEOUT) needs its own query; an average per day of an
  amount sums each day first; "its" refers to the chat's subject, not to the previous question's own narrowing; a
  follow-up counts the rows of the answer it goes on from; its time is checked against the hours of the answer before;
  a figure asked after an investigation is answered as one figure.
* A follow-up's answer that gives names, times or figures no result holds is sent back with a query made compulsory
  ("at what time was it?" after the day's maximum is read, not guessed).
* **A follow-up answered with the previous answer written again** (a root cause's whole report for "how many times
  were they killed?") is sent back once with the question it has to answer, said in the first sentence.
* **A field the question names is read**: "how many jobs were relaunched?" counts the flag RELAUNCHED, not another
  field's value that looks like it (said once when no query read it).
* A total minus its part (the sales minus the refunds of those orders) is not computed over one INNER JOIN, which keeps
  only the rows that have a part: the total over all its rows, the part through the join. A join of a raw index that
  the connector refuses (written WITH) is answered with the join that runs (the tables themselves, aggregated).
* Sizes in binary units are computed with binary factors; the statistics of single runs come from the runs' records;
  days written in full ("the day after 26 September") are said as dates.

Honesty
* **No zero for data that is not collected**; an absence of data is said first, then where it was looked for; a zero
  counted by a text search for a name no field holds is sent back (where its records are is looked for first).
* A health check with no check defined is said so, not counted as a check that failed.
* A query written in the answer with a result made up is run; an answer that stopped in the middle, or that only
  promises the answer or announces one more check ("let me verify ...") when out of calls, is asked again once; an
  unreadable tool call is retried once; the very same call sent a third time ends the calls (the answer is written
  from the results); an answer that ends inside a table row or a code block left open is asked again, whatever its
  length.
* A word of a data name is not a value (a value's word written as part of a queried table's name, "network receive
  errors" for a ..._network_receive_errs_total counter, is not taken for a team named network); a filter value that is
  another field's name is said; a question back ends with its question.
* When the calls run out after a check sent an answer back, the answer written last is given (with its marks), not
  "the model wrote no text" and a raw result; an answer written again after any check says nothing of the check; a
  check that corrects one detail (sizes in binary units, a count, a zero) asks for the whole answer again, not the
  detail alone.
* An answer built from a tool's result (the map, the dictionary, a dashboard's or a dataset's description) is not
  sent back for names no tool gave: its headings and the keys of its lists ("**Routing layer**", "- **Purpose**:")
  were taken for names, a tool made compulsory, and the model wrote in circles; an answer with no tool result behind
  it is checked as before. What an answer says was done to a note is checked in a chat about notes only.
* A step that had to call a tool and went round in circles, with no result yet, is asked for the call again (not
  for a final answer "from the results above", which were none).
* "Compare with X." after several measures compares every measure the chat asked, not the last one only.
* **A term the team defined with some values of a field is computed with those values**: "the orders delivered"
  computed with the orders paid too (a wider rule of the team, for sales, put in place of the definition) is sent
  back once (by code, `agent.definition_links`); a value another term of the question or the question itself names
  is allowed. The glossary given with a question says so.
* **"Which part has the most ...?" answered from single rows that repeat a part** (one trader's row for a book) is
  said with the result: the rows are summed, counted or averaged per part before the comparison.
* A day said in several words ("the day before yesterday", "3 days ago", "last week", "this morning") is one date:
  the words before it name the period's event ("closed the day before yesterday": the closing time).
* **A follow-up that names its subject and asks another measure** ("What was <name>'s average latency that day?"
  after "Which model had the most failures?") is about that subject, not the failures the previous question kept to
  (told by the earlier answers' queries, whatever words were used); the same name with no other measure ("And
  <other>'s?") keeps them. When a follow-up's conditions are sent back, the agent decides (a message with no scope of
  its own goes on from the chat's) instead of asking the user back; a question back asked again word for word for a
  new question is sent back.
* **"(a) OR (b) AND <filters>" is never run as written**: refused with the WHERE it means, "((a) OR (b)) AND
  <filters>" (a comparison of two days counted the first day's rows unfiltered when the refused call was sent again).
* **A level asked at a time of day is read at that moment** ("the memory use at 09:30"), not as the average of the
  hour that starts then: sent back once to read the samples at the moment.
* Sent back for the chat's period, an answer that says the period with no query run since is sent back with a query
  made compulsory (a follow-up's count over every day was said to be the week's).
* A failed call refused when sent again is no failure of the source, and a call without the expression an error
  names runs (SUM(CAST(n AS BIGINT)) refused by a metrics source, then SUM(n) refused too).
* An answer's opening "I have all the information needed ... No additional tool calls are needed." is removed.
* **A memory that applies only when the user says X** ("When the user says 'X', filter by APPLICATION='X'") is not
  given with a question whose chat never says X (told "applies only then", a model still filtered by X), and another
  memory that only names X ("the critical applications are X and Y") does not make that filter asked for a question
  it has nothing to do with.
* "It happens every night: was that related to the problem?" is answered after comparing with the other nights:
  what happens at the same hours every night is the usual, not the cause of a problem that happened once.
* A dashboard (a value that shows other parts) is never blamed as a cause.
* The metrics found by search_knowledge say the values of their small labels in all their data, beyond the hour
  the learning sampled ("result: error" only in an incident's hours), as describe_data of one metric does.

The fastest way
* A simple question searches the knowledge once and reads the dictionary at most twice before its query, and lists
  no databases once the dictionary said where the data is; after its fifth call it is told once to answer when the
  results hold the answer.
* "Which metrics ...?" asks for names: each new query of their values is sent back (two at most), not only the first;
  the same query sent again runs (when the values are needed to tell which ones).
* A search of the knowledge of one kind that finds nothing searches every kind (a runbook kept as a wiki page is
  found when the guides were searched); a search that found nothing is not the question's one search.
* **The knowledge given with a question holds the sentence that answers it**: of two pieces of one page found, the one
  that writes the names of the question is given ("which one is its primary?" gets "the primary runs on ...").
* "Which data stores ...?" lets a query keep the kinds of store (database, cache, broker, storage) without a send-back.

The knowledge search
* **The System map's explanations that the AI wrote are said so** wherever the agent reads them (the map's pieces of
  search_knowledge and of the knowledge given with a question, the brief's "What to do when following them",
  system_links): "- a monitors b (explained by the AI): ..." (a person's own words as they are). An answer gave the
  AI's advice on following an alert's link as "what the runbook says", the runbook itself in the same result.
* "guide", "doc", "runbook", "wiki", "documentation"... search the catalog's guides and the documents and sites
  together; a kind that finds nothing searches the documentation and the users' notes, then every kind.
* An excerpt of a piece is chosen by the words of the question it keeps whole: a runbook's line of steps was cut
  from the knowledge given with the question while its title was kept.
* `records_about` reads the servers (and groups of servers) the System map says the named parts run on: an alert of
  a cache is kept under the server it runs on.

Documents and sites
* **A wiki's pages are read through every way a page links to another**: through the site's own URL as its API gives
  it (a wiki read through another name or address), over http or https, with or without the default port, by a short
  link (…/x/AbCd), by title in viewpage.action?spaceKey=…&title=…, and in the storage format by address (ri:url) or by
  the page's id (ri:content-entity). A site read as web pages follows its links written another way (http or https,
  capitals, a default port), each page read once.
* A link's full address is said after its words when they do not say it ("the dashboard (https://...)").
* **"Pages" on each document**: every page read (title, address, space, size, links, images), the pages not read and
  why (not readable, no text, too large, docs.skip_titles, read by another document), and the limit of pages reached
  with how many linked pages were left. New addresses read 200 pages at most by default (was 20).

The LLM
* **supagent adapts itself to the LLM it is given**: what the server and the model do is found by a few small calls of
  made-up text (does the model reason first, does a short answer come back empty, does the server take
  reasoning_effort, chat_template_kwargs, tool_choice required and none, how the model writes a name, its context),
  kept for every process (web workers, Celery workers) and applied from their first call; what the answers teach (a
  field refused, a reasoning seen) is kept too. Made by the Test the LLM button (which says what supagent adapts), by
  `superset supagent test-llm`, and by the nightly learning when none is known or it is a week old.
* **Models that always reason (gpt-oss)**: room to reason added to every call, no stop strings, a cut empty answer
  asked again with more room, the harmony format read when a server leaves it in the text, names written with
  non-breaking hyphens or narrow spaces made plain, a closing answer asked with the tools declared and tool_choice
  "none", an output the server could not read retried as a call, not as an outage. New setting
  `llm.reasoning_effort` (empty: the server's default; low, medium, high). New setting `llm.keep_reasoning` (off; not
  measured): a reasoning model's reasoning sent back with its tool calls within one answer, as OpenAI advises for
  gpt-oss.

Learning
* One reading of the documents at a time; a diagram's source is read by the diagram reader only.

0.10.6.1 and 0.10.6.2 are in this release (their sections below).

Upgrade from 0.10.6.2: install the wheel and restart; tables v18 unchanged; two new settings (llm.reasoning_effort,
empty by default; llm.keep_reasoning, off).

## 0.10.6.2 — 2026-10-09

The team's reports of 9 October on 0.10.6.1: a value rejected in To review left the links and the items proposed with
it; the learning proposed values named with long phrases, proposed monitoring tools, infrastructure services and Java
libraries as applications, and linked the subjects to nothing; an Ansible repository that keeps its inventories per
environment (inventory/PRD/hosts, inventory/STG/hosts) had its environments' groups mixed in one.

Not measured again: the agent's answering code is 0.10.6's (a subject's links are said to it, never followed).
Checked before this release: the unit tests (42 new); the Ansible reader on the lab's 12 Ansible repositories, the old
reader against the new (the repositories with one inventory and no environment folder unchanged; the others in
levels such as "infra prod" and "infra staging"); a dry run on a lab map without the LLM: 13 subject links proposed for
4 approved subjects (100 with the first rule, two shared texts: too many, not kept), and the one connector proposed as an
application filed as a component.

To review
* **A rejected value takes its proposals with it**: the links drawn with it, proposed or approved, and the items given
  to it go when a value is rejected, retired or removed; what a person refused about it stays, so that it is not
  proposed again.

The learning's names
* **A learned value is a name**: 30 characters at most (`categories.learned_max_chars`) and 3 words at most
  (`categories.learned_max_words`; a name joined by - _ or . is one word), no sentence (its punctuation, an article
  first, a verb): else it is not proposed. A host's full name over the limit (svc.namespace.svc.cluster.local): its
  first label, the full name kept as another name. Never checked: a value that exists (a person's, the catalog's, one
  approved), the servers' and the groups' names, the values read in the data's fields.
* **What a part is**: a library or a framework the code is built with (log4j, jackson-databind,
  spring-boot-starter-web, lodash, a name ending -lib, -sdk, -common, -utils...) is not proposed; a monitoring tool
  (Prometheus, Grafana, Zabbix, an exporter...), an infrastructure service (DNS, LDAP, a proxy or a load balancer, a
  message broker, a CI server, an application server) or a database server is a component, or goes to a category of
  yours named for them (monitoring, observability, infrastructure, middleware, databases, libraries...). The AI's
  instructions say the same; the code applies it whatever the AI answers.
* **What waits from an older reading is put right** at the next learning: a proposal named with a phrase, or a library,
  withdrawn; a tool proposed as an application moved. A value a person approved, edited or refused is never changed.

Subjects
* **A subject's parts**: an approved part and an approved subject that 3 texts or more are about together (a fifth of
  the texts of one of them at least) are proposed linked, the part "relates to" the subject, with the texts as
  evidence, 10 parts per subject at most (`learn.subject_links`, on). Drawn on the System map once approved; the agent
  is told a part's subjects, and its paths (impact, chains, leads) never go through a subject.

Ansible
* **Inventories per environment**: a repository that keeps its inventories per environment (inventory/<ENV>/hosts,
  inventories/<env>/hosts.yml, <application>/inventory/<env>/hosts, inventory/<env>.ini...) gives each environment a
  level of its own: "orders PRD" holds that environment's groups, "web (orders PRD)", each holding its servers; a
  play's role runs on its group in every environment. A group named like the environment or the application
  (production, orders) is the environment itself. The application's name is the folder above the inventory, else the
  repository's name without its Ansible words (orders-ansible: orders). A repository with one inventory and no
  environment folder keeps its names. An environment named test (inventory/test/hosts) is read like the others, no
  longer as the repository's tests.
* A map that has the old groups: the levels and the groups per environment are proposed in To review, and the old
  group's links may be proposed for removal. Approve the new ones, then remove the old group (approved, the
  environments mixed) from the Categories page: its links go with it, and the servers are drawn under their
  environment (the map draws a server under the first group it was put in).

Upgrade from 0.10.6.1 or 0.10.6: the wheel on every host, restart; nothing to run (tables v18). New settings:
`categories.learned_max_chars` (30), `categories.learned_max_words` (3), `learn.subject_links` (on). INSTALL.txt,
*From 0.10.6.1 to 0.10.6.2*.

## 0.10.6.1 — 2026-10-09

The team's reports of 9 October on 0.10.6: a wiki document failed whole ("…/rest/api/content: HTTP 404: not found, or
not visible to this document's sign-in", 0 pages) when one page it leads to could not be read; the values seeded at the
start (the categories people wrote in the catalog, the ones the learning gave to the data's objects) could not be
removed from the Categories page.

Not measured again: the agent's answering code is 0.10.6's. Checked before this release: the unit tests; the readers
against local servers (a wiki whose child page answers 404, a page in a space the sign-in may not see, a page titled
"deprecated" with a page under it, an empty page with a page under it; a site with a missing page, a deprecated one and
an empty one); the Categories page in a browser (a value removed alone and with the new bulk removal, no page error).

Documents and sites
* **A page that cannot be read is skipped, the others are read**: a page under the document's page, or one its links
  name, that this document's sign-in may not see (404, 403, a login page) or that is not text is skipped and counted
  (the document's "skipped"); the crawl goes on through every other page and its links, down to the document's
  "Pages or files at most". The document's first page must be readable (else its error, as before). A diagram whose
  attachment cannot be read no longer fails the page.
* **Deprecated pages are not read**: a page whose title matches `docs.skip_titles` (default: "deprecated", any case)
  is not read, nor the pages under it and its links (the document's first page always is); empty: every page is read.
* **A page with no text** is not kept, and the pages under it and its links are still followed.

Categories
* **Every value can be removed**: the values seeded at the start had no remove action; every value now has one (Remove
  for a value in use, Reject for a proposed one), except the two aspects (functional, technical). A removed value is
  never seeded or proposed again; adding it by hand brings it back.
* **Remove the values shown**: once the list is filtered (a category, a state or words), an admin removes every value
  it shows at once, asked first with how many.
* The categories themselves (add, rename, remove one of yours) are in "Categories: add, rename or remove one, and
  where their values come from", above the values; a built-in one (subject, application, component) stays, its values
  removed one by one or with the bulk removal.

Upgrade from 0.10.6: the wheel on every host, restart; nothing to run (tables v18). INSTALL.txt, *From 0.10.6 to
0.10.6.1*.

## 0.10.6 — 2026-10-09

The learning proposes what the texts say, To review corrects what it proposes, and the agent's knowledge search follows
the System map. A team collecting and preparing its data with this release reviews fewer proposals that no text
supports, corrects the others in place instead of rejecting them, adds links of any kind from the Categories page, and
asks the agent questions that follow the map's paths. It is the release after 0.10.0: 0.10.4 and 0.10.5, measured and
not released, come with it (below). The agent's checks written after 0.10.0 are still off; what it reads is richer
(the map's paths, what a failure reaches, a metric's usage kept whole) and a reply about its no-tool check keeps the
answer.

Measured before release under a rule written before any result (totals; the held-out sets are never read). The first candidate (4d88f33) failed the learning clause on a fresh held-out corpus: link precision 0.687 against the 0.10.5 candidate's 0.750, beyond the 0.03 allowed. The cause, found on a development corpus written the same way (Promtail's configuration read as Prometheus'), was fixed, and the fixed candidate (ec7447b) was measured again from the start under the same clauses, on another fresh corpus (a port's container-terminal platform: an Ansible repository of 33 files with tests/, molecule/ and examples/ folders, and a wiki of 10 pages; 49 relations): 39 of 49 relations found (0.10.5 candidate: 37, 0.10.0: 30), 106 of 148 links right (0.716; 0.627, 0.509), no value from tests, molecule or examples on the map (5, 5), no more denied statements than the 0.10.5 candidate (2), and a second learning over the approved map removed nothing. Upgrade from 0.10.0 on a copy of a lab: tables unchanged (v18), every setting kept, health 200. The agent (the same model as 0.10.0's measurement): held-out set 69 and 65 answers right of 75, with 4 and 9 wrong answers not marked; main set 150 and 146 of 156, with 5 and 9 (0.10.0: held 73 and 71 with 1 and 3, main 149 and 147 with 5 and 5). The agent's clauses were NOT met (held: 13 wrong answers not marked over its two runs where 9 were allowed; 430 answers right over the four runs where 432 were required; 27 not marked where 20 were allowed): 0.10.6 is released by the owner's decision, for its learning and its knowledge search; on questions it was not developed on, the agent's answers are less reliable than 0.10.0's.

Known gaps: the agent's answers on questions it was not developed on are less reliable than 0.10.0's (above); a question asking what to check about parts whose data the agent cannot see ("search results are stale: what should be checked?") runs a whole investigation (more than 15 minutes on a slow model) before answering from the runbook; the main set's known misses remain (an average taken over the wrong rows, a follow-up keeping the filter of the turn before, "one week earlier" taken as the day before); the LLM's classification and its reading of the interactions were not measured again for this release (0.10.4's figures, below).

What the learning proposes: what the texts say
* **"Part of" from the AI only with its sentence**: the classification's LLM proposed "X belongs to Y" with no text
  saying it (on a lab map 33 parts "belonging to" a web application); now a proposal comes only with a sentence of the
  texts it read that names both and says it ("is part of", "one of", "inside", "consists of"...), quoted with it.
* **Interactions read by the AI**: the quote must name both parts; a subject (a topic) is no end of a link; "the
  server runs postgresql" is turned round (postgresql runs on the server); no flow (calls, reads, sends) to a server.
* **One name, one value**: a value waiting in To review under one category is the value of its name for the next
  batches (no twin proposed in another category); a subject the AI proposed with the name of a part the code or a
  configuration names becomes that part (its items with it); a group named like a subject is "name (group)"; a
  subject a person approved keeps its name.
* **Tests, fixtures and examples are no fact of the map**: a repository's `tests/`, `test/`, `testing/`, `testdata/`,
  `fixtures/`, `molecule/`, `examples/`, `e2e/`, `spec/` stay in the search but give no server, no group and no link
  (`tests/functional/all_daemons/hosts` gave "mon0 part of ceph-monitoring"); a group a real play names that only a
  test inventory holds stays the play's place, none of its test hosts read.
* **Where a part runs ends with its clause**: "the job running on the app group is responsible for reading from the
  DB" runs on the app group, not on the DB's; "reading from", "pushing to" and the other -ing verbs are read.
* **A scrape target that is a service** (a Compose service of another file of the repository) is no host the job's
  part runs on ("prometheus runs on otel").
* **Promtail ships logs**: a configuration with `scrape_configs` was read as Prometheus'; Promtail's (told by its
  positions file or its Loki push URL) is a log shipper's, its jobs (named after the services whose logs it reads)
  no "monitors" link.
* The reading's rules are version 0.10.6: the first reading after the upgrade reads every unit again once (a proposal
  the new rules no longer make is withdrawn).

To review corrects; the Categories page links
* **A proposed link is edited before it is approved**: its kind (belongs to, runs on, connects to, relies on, reads
  from, sends data to, monitors, triggers, is related to), its direction, its short and full explanations;
  *Approve* takes it as corrected.
* **Each warning with its own actions**: a value proposed twice (merge it, or reject the proposed one), a loop (keep
  one direction: the other is rejected), pages shared by two documents (disable one), besides *Set aside*.
* **"+ Link" at the top of the Categories page**, beside "+ Category": two parts found by typing, the kind from a list
  or in one's own words (the words people used before offered too, to edit), what to do when following it, one way or
  both.

The knowledge the agent searches
* **Paths in one call**: `system_links(names, depth=2|3)` gives "leads_to" (what the parts depend on, call, read,
  send to, and further, each step a link, the server at its end) and "led_from" (what leads to them: a failure's
  impact); never a circle.
* **What a server's failure reaches, in an answer's words**: a server or a group named comes with "if_it_fails", at
  any depth: what runs on it, on each of its servers (a group), on its group (it may go on on the group's other
  servers), then what depends on, calls, reads from or sends to those, and further, each with its step. "If db-01 is
  down, which applications stop working?" was answered with what runs on db-01 although the applications depending
  on those were in the paths; with it, the three applications are named. A part that runs on other servers too says
  so ("postgresql (component; also runs on db-02)": it may go on there), the server's own group and its own servers
  left out (they fail with it).
* **A metric's usage kept whole**: the knowledge given with a question shows a window of each piece around the
  question's words; a metric whose labels have long descriptions lost its last lines there ("SQL: a counter: use the
  column rate or increase, never SUM", the catalog's formulas), and "how many requests ended with a 503" was summed
  from the per-second rate. When the window leaves them out, they are given whole and the room is taken from the
  labels' descriptions (the labels and their values kept): on the lab's main suite, 23 metric lines gain the hint.
* **From a category**: `system_links(["applications"])` lists a category's values (80, with the count); the search has
  a piece per category (its count and 30 of its values).
* **A question about the system's build** (its parts, a chain, what depends on what, what a failure reaches, with no
  data word in it) gets the System map's, the documents' and the Context's pieces first, the data's objects after
  them, and no "where the value is" first: on the lab's demonstration map, of 40 such questions' expected names
  78 of 80 are in what the tools give (70 before these changes).
* The reading of the texts for interactions keeps to its time and reads long texts to their end (a long text went on
  at its next window in the next run; it was marked read after its first windows).

The agent
* **A reply to the no-tool check that speaks of the check keeps the answer**: an answer written without a tool is sent
  back once ("if the question really needs no data, give the same answer again"); a reply that spoke of the check
  ("No data query was needed ... provided based on the glossary") replaced the definition the user never saw. The
  answer it was sent on is kept, only when it holds no figure: a made-up number is never brought back.

0.10.5 (measured, not released; its content comes with 0.10.6): its knowledge clauses were met (on its fresh held-out corpus, kn15: 31 of 43 relations found, 99 of 109 links right; a second learning over an approved map removed nothing), and its agent was held: on the held set 68 of 75 twice, with 6 and 4 answers wrong and not marked, above the bar of 5 its rule had set (the agent's code was 0.10.0's; what it reads had changed).

What a team makes, kept
* **No removal for lack of evidence**: values, links, what is inside what and items added by hand are never removed
  nor proposed for removal because the documents, the LLM or the data say nothing of them; only evidence proposes a
  change, with approval: a link a person drew whose other direction the code or a configuration states (quoting the
  file and its line), a sentence that denies a link or puts it in the past (quoted), a text saying a value was retired.
* **Keep is remembered** with its reason, for every proposed removal: the same reason is not proposed again for that
  link; another reason (another sentence, another file) is.
* **A learning again changes nothing by itself**: a learned link a person approved is proposed for removal only once a
  document's text changed after the documents last stated it (`supagent_meta` understand_texts_at, the link's
  seen_at) and its words are gone from every enabled document. New proposals can still come (a name approved since is
  recognised in more sentences), never against what was approved: no link the other way round of an approved one from
  a page's words, no call from what holds data or messages to its clients, no link to a VIP (the service behind it
  gets it), no flow from a server or a group.
* **What is understood of a part added by hand**: its links get the AI's short and long explanations when they have
  none (a person's words kept); the sentences that say what a part is are found whatever its separators. A
  description written by the AI for a part with none (from the sentences that name it, its links and where the data
  has it, shown as *written by the AI* until a person saves one) is OFF (`learn.describe_values`): judged by hand
  against the lines each was given on the lab's demonstration map, 2 of 154 gave a part a role no line states, 1
  said a link the other way round, 7 said nothing of the part; the next release fixes that and measures again.

The documents and the code, read better (the reading's rules versioned: the first reading after the upgrade reads
every unit once)
* **YAML**: a file written as several documents ("---", comments, "---" again) is read; a playbook so written was
  ignored.
* **Ansible**: a play deploying with its own tasks places the services they start; a role carrying a Compose file of
  several services is no part (its files speak for their own tool); a table's "Target Group" column says where a role
  runs (its "all": every server).
* **Addresses**: an environment file is a configuration; an address naming a server or a VIP is the service there its
  line says (scheme, port, key's name); a templated password keeps an address whole; a fully qualified name is the
  inventory's host; an upstream `orders_backend` is orders; what holds a VIP is never behind it.
* **Prometheus**: a job's targets are its targets' list only (no label's value, no template's expression, no commented
  target, no localhost); a scraped part is no host its job runs on; each target quoted on its own line.
* **Pages and diagrams**: a PlantUML box is named by its label's first line, a box holding other boxes stands for the
  one it holds; an arrow with no word from a scraper monitors, from a dashboard reads, from a log shipper sends; a
  table with a holder's column ("Keepalived on") is a VIP table; a server or a group is where parts run, never what a
  page, a row or a flow is about; a server named after its service hides no part's name; "(... on host)" reads the
  hosts in its brackets only; a verb inside a part's name ("photo-store") is no verb; a denial stays in its clause; a
  diagram's box for many ("Services") is no part.

0.10.4 (measured, not released; its content comes with 0.10.6): The learning, on a fresh corpus written for this release by an LLM from a specification the reader's author did not phrase (an Ansible repository of 20 files and a wiki of 10 pages): 29 of its 45 relations found (0.10.0: 23), 83 of 91 links right (0.912; 0.10.0: 58 of 63), no denied or past statement read as a link, every server inside its own group (17 of 17), 2 of its 3 VIPs on the map with the service they front (0.10.0: none). Three earlier held-out sets: right links up on each (4 to 5, 3 to 4, 22 to 24), precision up on each. A question's part names: written with other separators 93 of 93 found (0.10.0: 14), with a one-letter slip 65 of 69 (0.10.0: 0), no part named wrongly (0.10.0: 28), ordinary questions naming a part by accident 4 of 121 (as 0.10.0). A value of the data named in another case or with other separators: 98.3%, 98.3%, 96.7% found (fresh sample). No planted secret stored on nine corpora; the two literal passwords of the fresh corpus stored nowhere. Upgrade from 0.10.0 on a copy of a lab: tables unchanged (v18), every setting kept, the first reading after it reads every unit once. With the LLM on the same fresh corpus (reported, not gated: the categories, what is inside what and the links' explanations are gated only through the map's structure, by rules): every link of the map explained short and long (91 of 91; the 75 "inside" relations are shown as nesting), 6 of the 91 explanations name a third part of the map, each a relation the corpus states (one adds a detail it does not: "point-in-time recovery"); 9 applications, 12 components, in the servers' category the 17 servers, 14 groups, the 3 VIPs and their 3 addresses, 27 values inside another; the LLM's reading of the texts proposes links of which about 4 in 10 are right (12 of 29 here, 8 of 18 on an earlier held-out corpus), in To review only; relations found after the whole chain 30 of 45 (stated in the repository 29 of 39, in the wiki 28 of 41). The agent (its checks written after 0.10.0 off): held-out set 69 and 68 answers right of 75 with 3 and 4 wrong answers not marked; main set 151 and 151 of 156 with 4 and 3; corrections (the held half: 8 cases of a first answer, then a user's correction, true or false): right then right 4, wrong then right 1, wrong twice 1, and right then wrong once, giving in to a false correction where the rule allowed none (the three builds before it: none); so 0.10.4 was not released, by its rule. The learning's figures here are 0.10.4's reader's; 0.10.5's was measured against it on the earlier held-out sets (above).

0.10.4: the documents and the code, read better (the reading's rules versioned: the first reading after the upgrade
reads every unit once)
* **Pages**: a denied or past statement is no link ("never calls", "used to read", "n'utilise plus"); the subject of a
  verb is the part before it, a clause after a colon or a "which" has its own; arrows between parts; a table of hosts
  ("Host | Role | Services"); a route ("through the proxy to the app server"); where a part runs and what it calls,
  writes or reads in French, Spanish, German, Portuguese and Italian; a misspelled part (a letter missing, one too many,
  two swapped); a list item stays one sentence (a page with lists gets new search pieces once, at its next reading).
* **Configuration**: Prometheus' scrape jobs and alertmanagers, Grafana's data sources, the Beats' modules and
  monitors, Monit's checks, Caddy's upstreams, in their own files or in a deployment's variables; a public address is
  its organisation's; `http://${CATALOGUE_HOST}:8080` is the catalogue; an address variable's default in code is a call.
* **Compose and Kubernetes**: a service's build folder and the folders it mounts speak for it; network aliases are its
  other names; extension files and Swarm stacks are read; a workload versioned after its application is that
  application; a templated manifest is read.
* **Ansible**: a role's services are other names of its part; a role making accounts or databases uses that database;
  a role publishing a web site is an application; the files a role copies named after their path are read, never one
  whose name speaks of a secret.
* **VIPs**: an address whose name says vip, a VIP variable, keepalived's `virtual_ipaddress`, a table's VIP column, a
  sentence naming a VIP: on the System map a VIP is an address (the servers' category) linked to the service it fronts,
  with the servers behind it in it; a caller's address on a VIP is a call to its service.
* **A question's part names**: written with other separators ("node exporter", `node_exporter`) or with a one-letter
  slip (6 letters or more, one part only, never a plural), the system around the question starts from that part.
* **What a person made**: never removed nor proposed for removal because the documents, the LLM or the data say
  nothing of it (a text saying a value was retired proposes its retirement, with the sentence); `reset-knowledge
  --categories` keeps the learned values a person's work rests on (a link drawn to one, a value put inside one, an item
  given to one); in 0.10.0 such a link went with its learned end.
* **The agent's checks written after 0.10.0, off** (to turn on after measuring them on your data): an answer that says
  a query ran when none did (`agent.claimed_query_check`), a doubt with nothing new (`agent.bare_doubt_check`), an
  announced step in -ing (`agent.announce_ing`), the limit a System map link names (`agent.link_limit_hint`),
  `check_health`'s brief crossings (`tools.brief_crossings`); 0.10.3's correction checked again on another path
  (`agent.correction_check`). README, *Checks of an answer before it is shown*.

0.10.2: the data and the categories
* **A value of the data found by the search, however it is written**: a question naming a server, a service, a status
  or any value the learning read (up to 1,000 per label or field) gets first which metrics' labels and indices' fields
  hold it, written as the data writes it (its case: a filter needs it), and the category values named so; written in
  another case or with other separators ("web shop", "WEB_SHOP" for "Web-Shop"; up to five words read together, the
  longest match first: a word inside a value is not a value alone); a category value named by one of its other names
  says where it is in the data. These pieces come on top of the documents' pieces, never in their place, and only for
  the databases the user may query (`search.values`, on).
* **Where each part is in the data**: the links panel of a part (Categories page, System map) says, per label or
  field, the value as written there and its metrics or indices, for the databases the user may query.
* **The category a label holds, proposed**: a label or a field holding several values of a category (3 at least and
  a fifth of them, a good part of its own values being the category's), not read for it yet, waits in To review
  (*Where the categories are in the data*); an admin reads the category from it (`categories.fields`: the agent knows
  where the category is in the data, and the next learning proposes the label's other values as values of the
  category) or sets it aside.
* **What could confuse the agent or the search, in To review** (`superset supagent lint`): a value proposed again in
  another category ("X is an application already and is proposed as a subject": merge it in one click, or reject or
  rename it), one name for two things, one thing written two ways in a category ("web-shop" and "Web Shop", "invoice"
  and "invoices": merged in one click, the other writing kept as another name; a value inside or running on another
  is not proposed), the System map in a circle (parts of each other, two parts each running on the other), documents
  holding the same pages (a document whose every page another holds: disable it), a term defined twice differently.
  Each says why and what to do; *Set aside*: not said again.
* **The values' index built in a fraction of a second** on a large dictionary (a label kept once per metric is read
  once: 3,000 metrics with 10 labels, two at the 1,000-value cap, and 300 indices: 0.21 s instead of 7.9 s).

0.10.1: what measuring 0.10.0 showed
* **Three Ansible idioms read**: a play's hosts written with Jinja (a variable from the play, the inventory or a role's
  defaults, its `default('x')`, `groups['x']`), a role kept to one group by its condition (`when: inventory_hostname
  in groups[...]`, `'x' in group_names`), a playbook, an inventory or variables given as a sample to copy
  (`site.yml.sample`, `hosts.example`). Measured against 0.10.0's reader by a rule written first: on held-out classic
  Ansible projects where each role runs 19 of 25 found at 86% right -> 100% right, the repositories' links 18 -> 20 of
  22, nothing lower on two other sets; on a large community project (sample plays, templated hosts) 4 -> 31 of 32.
* **An approval reaches every process's search**: a value or a link of the System map approved, edited or removed
  is in the search before the next question of every server process (a stamp in supagent_meta written after the
  change's commit, read at most every 2 s); in 0.10.0 the chat's answers, which run in the Celery workers, saw it at
  the hourly indexing only (or after `superset supagent index`).
* **Each wiki page read once**: a wiki read to the last page its links lead to, given as one document per space whose
  pages link to each other, had every page read, cut, embedded and understood once per document; a page is now the
  document's with the lowest id that reaches it (a document removed or disabled gives its pages to the next one at
  its next reading). On a development wiki of three spaces: 66 pages read, pieces and units -> 24. The Context's
  wiki pages are made per space whatever document read its pages (they were per document, each listing every page).
* **To review filtered by a word**: a part, a repository, a document (what a proposal names or where it was read);
  the counts are the filter's and *Approve all shown* / *Reject all shown* (values and links) act on what it shows,
  so that what one repository proposed is reviewed at once. The short explanation's hint follows the link's kind.
* **A classification run keeps time for the links**: the items given to the LLM take half the run at most when the
  links are read and explained after them, a quarter of the run is kept for the explanations, the reading has the
  rest (on a big platform the items used the whole run and the explanations were left a minute).

Upgrade from 0.10.0: the wheel on every host, `superset supagent init` once (no table changes: v18), restart; the first
reading after it reads every unit once. From 0.9.6.x: the same, the tables go from v17 to v18. INSTALL.txt,
*From 0.10.0 to 0.10.5* and *From 0.9.6.x to 0.10.5*.

## 0.10.0 — 8 October 2026

The knowledge release: the search finds what the documents, the code, the catalog, the data dictionary and the System
map say, misspelled or not; the documents and the repositories are read for what they state (who calls whom, what
runs where, which database, where the logs go) and proposed for the categories and the System map with their evidence;
the System map, with its links' explanations, is searched like the rest. 0.9.7's checks of the agent's work (never
released) are in it too.

Measured before release on 7 and 8 October 2026 (the same LLM as before, the lab's questions; the held-out sets never looked at while building, totals only): the agent on the held-out questions 73 of 75 and 71 of 75 right in two runs, 1 and 3 wrong without a warning (0.9.6's first held-out run: 70 of 75, 3); on the main suite 149 of 156 and 147 of 156 in two runs, 5 and 5 wrong without a warning (0.9.6: 6 and 6); on a fourth set of harder general questions (development material), one run: 13 of 16 (3 wrong without a warning); the investigation scenarios were not run on this build. The knowledge search on 2,311 public documentation pages, 3,169 held-out queries, with production's embedding model (bge-m3), the right page first / among the ten first: clean questions .667 / .917 (before 0.10: .523 / .843), a word with two typing slips .514 / .820 (.182 / .483), a name with a typo .637 / .868 (.302 / .577), a name with other separators .687 / .918 (.374 / .725), three misspelled words .617 / .928 (.400 / .844). No planted secret kept or searched on eight test corpora (every secret line masked). The upgrade rehearsed on a copy of a lab's database: 0.9.6 to 0.10.0 (tables v17 to v18 in 8 s, every setting kept), back to 0.9.6.9 with and without its init, forward again, the backup restored identical.

Changed after that measurement, in the learning and in the search, not in the agent's code (the agent reads what they
give: the links' explanations through the System map's pieces and its brief, the search's pieces): the explanations of the links (supagent/knowledge/interactions.py: each kind explained as what it is; supagent/cli.py: interactions --explain [--again]), checked on two development corpora, the same links explained by the old and the new prompt and judged by a rule written before reading them: the parts that run on a place right 31 of 31 against about 12 of 31, and 28 of 28 (five short explanations weak) against 21 of 28; the flows no worse, fewer other parts named; --again run with the LLM on a copy, an admin's words kept. The same page read by several documents (supagent/knowledge/search.py, the cap of a search's pieces): no piece shared in the measured environment, so the figures above are unchanged; on a development wiki of three spaces, five searches' distinct pages among the first six 2, 2, 2, 6, 4 -> 6, 6, 6, 6, 6, the page each one is about kept. Unit tests: 1113 passed.

Known gaps, measured on a fresh set read once (six public repositories and a wiki of three spaces never seen before,
totals): the links between parts that the repositories' configuration states are read well (67 of 78 found; 71% of the
links read are right); the relations the pages and the code state, scored one by one, much less (29% found, 42% of
those read right; 13% and 26% with the right kind of link); where each part runs 2 of 12 (8 of them Compose services
deployed by an Ansible play, not read yet); an inventory's hosts in their groups 10 of 11. On classic Ansible projects
never seen before (held-out set, totals): where each role runs 19 of 25 found, 86% of what is read right; the hosts in
their groups 18 of 24, all right. Every proposal waits in To review for a person: review before approving. Not read
yet: a name qualified by its application ("the storage Prometheus") told from a same-named part of another one;
Compose services deployed by an Ansible play; a host named by its IP address in a sentence. To review can be long on a
very large Ansible project. Several documents of one wiki whose pages link to each other each read, cut and embed
every page their links reach (the search gives it once): one document per wiki reads each page once.

Known gaps of the agent, seen while measuring the builds after this one (the same code is in this one): a follow-up answered from the chat's own figures, without a new query, can say that a query was run (once in 156 questions); a reply that disputes an answer ("that's wrong", "are you sure?") has no check of its own: the agent may defend its figure, or change its reading, without a new query; the team's health checks report a breach only when it lasts the check's duration, so a short peak above a limit that a System map link names is not shown (ask for the metric itself over the period).

The knowledge search
* **Misspelled and hard questions**: the three ways of the search (words, near spellings, meaning) fused by their
  scores, and a question written as a sentence fused by ranks, a list of keywords or a name by scores; a word read
  with two typing slips from the documents' own words; the names the documents write found as typed, exactly or
  nearly; a judge before any LLM help: a weak search (a word near the knowledge's words that nothing reads; a
  reranker's low score with `rerank.judge_floor`) written again once by the LLM and both searches fused
  (`search.rewrite` = weak, on; `search.rewrite_seconds`); the questions found well never wait for it.
* **The System map in the search**: each approved value of a category is a piece of its own: its description, its
  other names, the category it is drawn inside, what it is part of and its parts, and every approved link it has,
  both ways, with the link's short and long explanations; written again at the next indexing when a value or a
  link is added, approved, edited or removed (hourly, or at once with `superset supagent index` after a batch of
  approvals). A proposed or rejected one is not searched.
* **A glossary's terms are not capped** (0.9.7, `search.terms_uncapped`): each term and each rule a piece of its own.
* **A page several documents read comes once**: a wiki's spaces whose pages link to each other, each read to the last
  page its links lead to, held every page once per space (a search's first six were two pages three times): its
  sections come once, two pieces of it at most, whatever document read it.
* The knowledge block given with each question keeps its room for the pieces (the words no piece holds are named by
  the search tool only).
* **Secrets masked before anything is kept or searched**, three more formats: a connection string's password with
  any character up to the next `;` (ADO.NET, Npgsql, ODBC), a secret given as the default of an environment lookup
  (`os.environ.get("API_TOKEN", "...")`, getenv, ENV.fetch), and a secret written in a sentence in the usual
  languages ("Mot de passe ... :", "Passwort für ...:", "the API key is ..."); a plain word, a reference or a
  placeholder after the label is not.

The documents and the code
* **A wiki read to the last page its links lead to**, each page with its links, its images' text and its diagrams
  (draw.io, Gliffy, Mermaid, PlantUML read from their source).
* **What the documents and the code state, read without an LLM** (`knowledge.understand`, on): who calls whom (the
  addresses code and configuration reach), the databases written and read, the caches, where the logs go, the
  metrics registered, the indices a shipper writes; code cut at its declarations for the search, each piece saying
  what it is part of (its file, language, repository, service). `superset supagent understand [--propose] [--show]`.
* **Repositories read across their files**: an Ansible project (its inventories, read even without an extension:
  every host in its groups and the groups in theirs; its plays: what runs where; its roles judged a part when they run
  a service or deploy an application, else a base role; its templates naming another group: who reaches whom), a
  Kubernetes repository (a workload's environment and the ConfigMaps it takes), a Docker Compose file (depends_on,
  links, the addresses in a service's environment). What a repository is is said on its Context page ("An Ansible
  project: 2 inventories (12 hosts in 5 groups), 4 playbooks, 9 roles; what it deploys: ...").
* **Proposed with their evidence** for the categories and the System map (`knowledge.propose`, To review), compared
  with what exists: parts as values, servers and their groups (the server category), the links between them; a
  proposal is not withdrawn when a reading suddenly finds less (a document not fetched a moment).
* **Context pages from what the documents and the code state**: a page per part (its other names, its code, what it
  uses and what uses it, its data, the pages about it, the repositories it was read in), per server group, per
  repository and per wiki space.
* **The catalog's guides, notes, rules, definitions and glossaries** read with the documents.
* **Each kind of link explained as what it is**: the short and long explanations the AI writes for a link were asked
  as flows for every kind (0.9.6 too): a part that runs on a server "waited for the health of" the other servers or
  "read its configuration from" the place it runs on. Now a flow says what the first part waits for, reads, sends or
  uses; a part that runs on a place what it is or does there and what to check on that place (health, resources,
  restarts); a monitor what it watches; each link from its own two parts only. `superset supagent interactions
  --explain` writes the missing explanations at once; `--again --kinds runs_on,monitors` writes again those the AI
  wrote alone for those kinds (an admin's words stay, the flows keep theirs), continuing where the last run stopped,
  until it says done.
* The LLM's reading of the pages (`knowledge.understand_llm`) is off by default: measured, it added more wrong links
  than right ones.

The agent
* **The whole picture for a question of how parts are connected** (where something runs, what it calls or uses,
  where its data or logs go, what a failure reaches; also in French): the System map's interactions one step out and
  one further, as an investigation has; a server says what runs on the groups it is part of.
* **An answer the model wrote beside a tool call is not lost**: a last message that only points back to it gets it
  back.
* From 0.9.7: **a value held by another field** (`agent.value_elsewhere`), **a share over an inner join**
  (`agent.share_join_check`), **a follow-up keeps the chat's period** (`agent.period_window_check`), **a LEFT JOIN
  made inner** (`agent.outer_join_check`), **a query shown that was not run** (`agent.shown_sql_check`); the period
  check reads `BETWEEN '<first day>' AND '<last day>'` on a field of days as ending with that day; the examples the LLM
  reads are neutral.

The changes of 0.9.6.1 to 0.9.6.9 are in 0.10.0.

Upgrade from 0.9.6.x: the wheel on every host, `superset supagent init` once (tables v17 to v18), restart. INSTALL.txt,
*From 0.9.6.x to 0.10.0*.

## 0.9.6.9 — 6 October 2026

The System map edited where it is drawn: each change saved at once.

Not measured again: the agent's answering code is 0.9.6's (see 0.9.6). Checked before this release: the unit tests (1012 passed, among them every change of the map through its API, who may and may not make it) and the page in a browser (below).

* **A funnel** on each category's name and each part's box filters the map on it; a second click, no longer.
* **A part's panel** (editors): what it is inside, each with "Take it out"; "Put it inside" another part (found by
  typing), moved (out of the part of that category it was in) or copied (inside both); "Add inside" a new value;
  "Remove this value…" (who may delete). Never inside itself nor inside what is inside it.
* **A category's ⓘ**: add a value, add a subcategory (drawn inside it), choose the category it is drawn inside;
  **+ Category** in the legend makes a category.
* Links were already added, changed and removed in a part's panel ("+ Add a link").

Checked in a browser on a synthetic map (200 servers with their disks, partitions and cpus, applications,
components): the funnels, a server copied inside a second application, a disk added inside a server, a value and a
subcategory added, a category made, a value removed; no page error.

Upgrade from 0.9.6.8: the wheel on every host, restart; nothing to run (tables v17).

## 0.9.6.8 — 6 October 2026

Two corrections of 0.9.6.6 and 0.9.6.7.

Not measured again: the agent's answering code is 0.9.6's (see 0.9.6). Checked before this release: the unit tests (1010 passed) and both commands on a PostgreSQL copy of a lab's database (below).

* `reset-knowledge` takes the Context pages it wipes out of the knowledge store and the vectors too (0.9.6.7 left them
  there until the store's next sync: the search could still give them).
* The three-roles setting is read without touching what Superset's role sync is doing: a first `superset init`, before
  supagent's tables exist, could lose the sync's work with 0.9.6.6 and 0.9.6.7 (`superset supagent init` after it
  repaired it).

Both commands were run on a PostgreSQL copy of a lab's Superset database: `roles --apply` (Admin, Editor and Viewer;
`superset init` made no Alpha nor Gamma again; Editor deletes nothing), `--undo` (every user's roles as before);
`reset-knowledge --yes` (a backup, the learning's values, links and Context pages wiped, a person's values kept),
`restore` (every count as before).

Upgrade from 0.9.6.7: the wheel on every host, restart; nothing to run (tables v17).

## 0.9.6.7 — 6 October 2026

A way to wipe what the learning made and make it again: the Context, the categories' values with their descriptions,
the System map's links with theirs (e.g. once a version reads the documents better).

Not measured again: the agent's answering code is 0.9.6's (see 0.9.6). Checked before this release: the unit tests (1010 passed, among them a wipe that keeps what people made and a restore of its backup that puts every row back).

* `superset supagent reset-knowledge --context --categories --links` says what would go and what stays; nothing is
  changed. Goes: the Context pages the agent wrote, the values read in the data or proposed by the LLM with the items
  they were given, the links neither drawn nor described by a person; every item is classified again. Stays: the
  values a person added (with their descriptions), the links a person drew or described, the Context pages a person
  wrote, the items a person gave a value (`--all`: those go too, and the categories' descriptions). The categories
  themselves (their names, fields, what is inside what) always stay.
* With `--yes`: a backup of the knowledge first (nothing is wiped when it cannot be made, e.g. while a learning
  runs), then the wipe; the command says the next steps (learn, classify, interactions --again, context --build
  --force, then To review) and the way back (`superset supagent restore <backup> --parts categories,context --yes`).

Upgrade from 0.9.6.6: the wheel on every host, restart; nothing to run (tables v17). INSTALL.txt, *From 0.9.6.6 to
0.9.6.7*.

## 0.9.6.6 — 6 October 2026

Three roles only, Admin, Editor and Viewer, when you want it: supagent's AI roles merged into Superset's own.

Not measured again: the agent's answering code is 0.9.6's (see 0.9.6). Checked before this release: the unit tests (1008 passed, among them the roles applied and undone: only Admin, Editor and Viewer, Superset's role sync not making Alpha and Gamma again, a Viewer chatting, every user's roles back), the dry run on a PostgreSQL lab.

* `superset supagent roles` says what would change and what stops it: the roles renamed and removed, the users and
  groups moved; superset_config.py naming Alpha, Gamma or an AI role (`AUTH_USER_REGISTRATION_ROLE`,
  `AUTH_ROLES_MAPPING`, `PUBLIC_ROLE_LIKE`…: it stops until they name Editor, Viewer or Admin); row level security
  filters or dashboards given an AI role.
* `--apply`: Alpha becomes **Editor** and Gamma **Viewer** (the same roles: their users, row level security filters
  and dashboards keep them); AI Admin's users get **Admin**, AI Editor's Editor, AI Viewer's and AI Agent's Viewer;
  the AI roles are removed; a copy of every user's and group's roles is kept.
* From then on `superset init` makes Editor and Viewer where it made Alpha and Gamma: Editor = Alpha and SQL Lab
  without deleting, with the knowledge written (no settings); Viewer = Gamma without anything that changes
  something, with the chat; Admin = everything. `superset supagent grant <user> --role viewer|editor|admin` gives
  them.
* `--undo`: Alpha, Gamma and the AI roles again, every user's and group's roles as they were.
* Nothing changes until `--apply`.

Upgrade from 0.9.6.5: the wheel on every host, restart; nothing to run (tables v17). The steps for the three roles:
INSTALL.txt, *From 0.9.6.5 to 0.9.6.6*.

## 0.9.6.5 — 6 October 2026

The System map in levels: categories drawn inside others, opened and closed with a click; the map filtered on a
part; big categories grouped by what their parts hold.

Not measured again: the agent's answering code is 0.9.6's (see 0.9.6). Checked before this release: the unit tests (1006 passed, among them: with categories inside others, the values, their links and the agent's picture of the system are the same), the page in a browser (below).

* **A category inside another** (Categories → Edit → Inside): a server's disks drawn inside the server, a disk's
  partitions inside the disk, its cpu inside it, as many levels as the categories go. Each value is drawn inside the
  value it is part of (else runs on); the line at the bottom of a box opens or closes what is inside it (this browser
  remembers; a category's ⓘ opens or closes them all). A category named after another (`categories.qualified`) is
  inside it unless you choose otherwise. Never inside itself nor in a loop.
* **A value inside another of its category**: a sub-subject inside the subject it is part of.
* **The map filtered on a part** (the box above the map, or "Filter the map on it" in its panel): the part, what it
  is in, what is inside it every level down, the parts it is linked to; a chip says what the map is filtered on.
* **Big categories grouped by what their parts hold**: servers by the components that run on them ("holding grafana
  + redis · 26 servers"), as the links say (read in the metrics' labels, or drawn by people: "runs on", "hosted on",
  "deployed on"); or by what they belong to (their application), as before. Each viewer chooses in the category's ⓘ.
* Display only: what the agent reads (the values, their links, the system around a question) does not change.
* 0.9.6.4's sentences of the parts: among sentences of the same score, the first shown can differ from 0.9.6.3's
  (the texts are read in the order they were made); the sentences found are the same.

Checked in a browser on a synthetic map of 5,522 parts and 6,812 links (servers, disks, partitions, cpus,
sub-subjects): drawn in about 1 s; three levels opened; the filter on a server; the groups switched; the PNG export.

Upgrade from 0.9.6.4: the wheel on every host, restart; nothing to run (tables v17).

## 0.9.6.4 — 6 October 2026

The System map answers in under a second on a big platform (it could take about 20 seconds).

Not measured again: the agent's answering code is 0.9.6's (see 0.9.6). Checked before this release: the unit tests (1004 passed), the map's data and the page timed on a synthetic map before and after the change (below), the sentences found compared with 0.9.6.3's on random texts.

* **The sentences that explain the parts are read in the background.** For each part with no description, the map
  shows the sentence of a document, a guide or a Context page that says what it is. Its request read every text to
  find them: up to 8 s each time, again in each Superset process, again whenever a text changed, and the parts after
  the first 2,000 waited for a later reading. A job now reads them once for every process (kept in Superset's
  database), when the texts change or when parts are new; the map shows them at its next reading (the first time, a
  few seconds later).
* **What exists now is read once per document**: the map counted each part's items by reading the name of every
  piece of the search (hundreds of thousands with a repository's code); now one row per document, kept 30 s.
* **The page asks again less often when the server is slow**, never while a reading runs.
* An error while reading the admins' list of what investigations still lack no longer breaks the map.

Measured on a synthetic map (4,240 parts, 4,800 links, 50,000 pieces of documents): the map's data in 0.65 s the
first time and 0.26 s after (9.9 s before), the page drawn in 1 s (9.5 s before); with 300,000 pieces, 0.27 s, and
21 s for the reading in the background. The sentences found are the ones 0.9.6.3 found (tested on random texts).

Upgrade from 0.9.6.3: the wheel on every host, restart; nothing to run (tables v17).

## 0.9.6.3 — 6 October 2026

Two more kinds of secret masked in what the documents give, before anything is kept.

Not measured again: the agent's answering code is 0.9.6's (see 0.9.6). Checked before this release: the unit tests (995 passed), the two test corpora of the documents' reading (no planted secret in the stored text nor in the search's pieces).

* **A DSN without a URL scheme**: `user:password@tcp(host:port)/db` (Go's MySQL driver), `user:password@host:port/db`.
* **A key held by a name that says so** (`SIGNING_KEY`, `apiKey`, `RATES_KEY`...) given a literal value.
* An e-mail address, an ssh address, a call (`make_key(x)`) are not taken for secrets.
* A document read before keeps its text until it is read again: read the repositories again (Documents and sites →
  Read again).

Found by a corpus written to test the reading of repositories (a lab's, kept out of the code): two of its four planted
secrets stayed in the stored text with 0.9.6.2; none with 0.9.6.3.

Upgrade from 0.9.6.2: the wheel on every host, restart; nothing to run (tables v17).

## 0.9.6.2 — 6 October 2026

The team's request of 6 October: a Bitbucket repository must connect easily.

Not measured again: the agent's answering code is 0.9.6's (see 0.9.6). Checked before this release: the unit tests (994 passed), the addresses of the five forms (Data Center, a personal repository with a context path and a user, without .git, Cloud with and without a user) read as their repository and signed in to the same site.

* **A repository's clone address** is read as the repository, its default branch: Data Center
  `https://host/scm/KEY/repo.git` (a personal one `~user`), Cloud `https://bitbucket.org/ws/repo.git`, with or
  without a `user@` in it.
* **A big repository's folders are all listed**: the listing grows with the files asked (Cloud lists one folder a
  request).
* Corrections of 0.9.6.1's notes: the secrets written in a file are masked in every file a repository gives (its
  documentation and text files too, not only with "all its code"); and its check at a new commit asked for the three
  files that had changed: two were read and the third, deleted, was removed (not "three changed files read").

Upgrade from 0.9.6.1 (or 0.9.6): the wheel on every host, restart; nothing to run (tables v17). INSTALL.txt, *From
0.9.6.1 to 0.9.6.2*.

## 0.9.6.1 — 6 October 2026

The team's reports of 6 October on 0.9.6: Context pages that stopped in the middle of a sentence and did not go on,
no way to reject a new Context page, a wiki not read because of its certificate, a Bitbucket repository's code not
read.

Not measured again: the agent's answering code is 0.9.6's, measured before its release (see 0.9.6). Checked before this release: the unit tests (989 passed); the Context pages built read-only from a lab database; the documents' readers against local servers (a site whose certificate no system CA trusts: refused with how to read it, then read with its CA file, then read without the check; a Bitbucket repository read in full, then at the same commit with nothing read, then at a new commit with only its three changed files read and a deleted one removed).

The Context
* **Pages complete**: a description was cut at 200 characters, in the middle of a sentence ("... and a"): whole
  sentences now. A data source's page gives its main indices' documents and time range, and the fields (or labels)
  of its first three main indices or metrics, the described ones first (`context.fields_shown`, 30).
* **AI-written pages**: 3,000 tokens a page; an answer cut by that limit is asked to go on (twice at most); a
  reasoning cut before its end is never kept as the page; still cut, the page says where it stops and is written
  again at the next build.
* **The build goes on**: one page whose LLM call fails (an empty answer, a timeout, a prompt too long) no longer
  stops the build: the other pages are written, the search is updated, the run says "partial" with the pages not
  written.
* **Reject a new page** (To review): shown to nobody and not searched, proposed again only when its sources change;
  a change kept as it is is no longer proposed again with the same sources.

Documents and sites
* **The site's certificate**: checked (as before), checked with a CA file (the document's, or `docs.ca_bundle`:
  the company's root CA), or not checked (the document's choice, or `docs.verify_tls`); a site whose certificate
  is not trusted says so, with these ways to read it.
* **A Bitbucket repository's code** (*A repository: read*: all its code too): the source code of every common
  language, build and deployment files, 5,000 files at most a document; never the files that hold keys (`.env`,
  `*.pem`, `*.key`...) nor the vendored and built ones (`node_modules`, `dist`, `*.min.js`, lock files); the
  secrets written in the code (a password, token or key given a value, a URL's password, a private key) masked.
* **Read again only as far as it changed**: the branch's last commit is kept with each file; the same commit,
  nothing is read; another commit, only the files changed between the two.
* **The search**: a document's pieces are named after their page: a changed page makes again its pieces only (at
  the first index after the upgrade, the pieces of the documents read from an address are made again once).

Upgrade from 0.9.6: the wheel on every host, restart; nothing to run (tables v17). INSTALL.txt, *From 0.9.6 to
0.9.6.1*.

## 0.9.6 — 6 October 2026

The team's requests of 5 October: roles and teams, the System map's links and inventory, a search that reads
misspelled words and large documentation, the Context validated by people, and an agent that does not repeat a
failing call and keeps to a hard limit of calls.

Measured before release on 6 October 2026 (the same LLM as before, the lab's held-out questions, never looked at while building): this version's first held-out run, 70 of 75 right, 3 wrong without a warning, no error (0.9.4: 69 and 69 right, 5 and 3 wrong without a warning); the smoke test 5 of 5. A first build of 0.9.6 with the question's reading on scored 63 of 75 (8 wrong without a warning) on the same held-out questions; on the main suite its answers showed that the reading misled follow-ups, so the reading is off by default and that build was not released. This version was chosen after that held-out result was seen. The full measurement (two runs of each suite, two investigation runs of each version, against 0.9.4) is still running: its result comes with the next release.

Roles and teams
* **Three roles** made by `superset supagent init`: AI Admin (everything), AI Editor (charts, dashboards, datasets
  explored, SQL Lab, the knowledge written; no settings, no deletion), AI Viewer (reads and chats; their data: none
  given by init, `--viewer-data all` or per team). The role AI Agent of earlier versions is kept as it was.
  `superset supagent grant <user> --role viewer|editor|admin`.
* **Teams are Superset's groups**: a note or a memory can be for a group (its members only); the search finds a
  group's notes for its members only.

The System map
* **One kind of relation, the link**: what it is (its description), what it does (what to do when following it), its
  way or both ways, several between two parts; "part of" became links ("belongs to") at the upgrade (tables v17). A
  part's links on the map and in Categories → Links…; an AI Editor proposes a removal, an AI Admin removes or keeps
  it; the learning proposes removing a link whose sentence or text is gone, or that the data no longer shows.
* **Links read from the data**: the values two category labels of a metric's series carry together (a component
  and its server, a server and its tenant) are linked at once; an index's are proposed. A category can be named
  after the part it belongs to (`categories.qualified`: "srv-1 /dev/sda1").
* **Hundreds of parts**: a big category shows its parts by what they belong to (servers under their application),
  each group opened with a click; long lists paged (a 718-part lab map: 7,969 drawing elements to 2,827).

The knowledge search
* **A misspelled word is read as the knowledge spells it** (a letter missing, doubled, swapped, a key next to it, a
  space inside, two words run together), said in the chat's step, the search box and the agent's background.
* **Documents cut at their sections** (Markdown, web and Confluence headings), titled with their headings; two pieces
  of a page at most; the agent reads the part of a piece its words are in.
* Measured on 2,311 public documentation pages: the right page among the ten first 81 → 90 out of 100 (words), 87 →
  93 (with a small embedding model); with one word misspelled 39-47 → 80-86.

The Context
* **A change is validated by a person**: the page shown stays until approved; a newer change replaces the one not
  reviewed yet, with what it no longer says listed; the old and the new version side by side in red and green; Edit
  before approving.
* **The Context as a book**: parts, numbered chapters, a summary, the related pages of each page; PDF and Word.

The agent
* **The request read first, off by default** (`agent.read_question`): the question written again as one precise
  request in the team's names (shown as "Understood as"; an LLM call of its own, at the same time as the routing
  call), used to find the earlier requests like it; with it, a general question (a script, a definition) is answered
  without the platform's data. Measured before the release, the reading misled follow-ups ("that" taken for the
  last figure, "the same weekday a week earlier" read with the names of unrelated charts): it stays a setting until
  it does not.
* **No repeated failing call**: the same call failing the same way is not run a third time; a column name not found
  gets the closest ones.
* **A hard cap of tool calls** per question (`agent.max_steps`, `agent.max_steps_big` for big work), said to the
  agent as the last calls come.
* **A Helpful answer is kept as a summary** the agent writes of the whole discussion (a title, a description, the
  steps, the checks), corrected by a person.
* One figure of a period is computed by the database, not added up from its hours.
* **A part made of other parts is checked with them** in an investigation (`agent.with_parts`): a pool's health checks
  and records include its servers', each breach found that way saying through which part.

The chat
* Wide tables fit (no word broken letter by letter; they scroll in their own box); the question box is resized from
  its top edge; the dark mode follows Superset's (black background).

## 0.9.5 — not released on its own (its changes are in 0.9.6)

Observability: logs of several shippers, traces, data streams and the metrics of many exporters, learned and read
without being told where things are; and the general fixes the observability probes and a third general probe found.

Measured on 6 October 2026 against 0.9.4 (two runs of each suite, the same LLM): held-out questions right in both runs 69 of 75 (0.9.4: 65), wrong without a warning 3 (0.9.4: 8); the main suite 144 of 156 right in both runs (142); the held-out investigation days 475 points (400); the investigations of the dev and test days 1,695 points against 0.9.4's 1,805, in one run of each. Its rule asked for no loss on any of the five, so 0.9.5 was not released on its own. Two more runs of the three investigations that lost most then gave both versions the same totals (205 and 245 points each): the drop was within the run-to-run spread of single runs, and 0.9.6's rule compares two runs of each version. 0.9.6 carries 0.9.5's changes and was measured with them.

What the learning finds in the data (no LLM; each step can be turned off in the settings)
* **The kind of each index**, from its fields alone: logs and their shipper (Fluent Bit's Kubernetes filter,
  Logstash / Elastic Common Schema, the OpenTelemetry Collector, other logs with a line and a level), spans of traces
  (Jaeger, OpenTelemetry: durations and their units, the parent span, the service a call goes to, errors), Kubernetes
  events, alerts, an inventory, metrics stored as documents (OpenTelemetry data points, Metricbeat). describe_data says
  where each thing is (the line, its level, the service, the pod, the node), how a trace is counted, and that a level
  may only be in the line's text; a table of business data gets nothing.
* **Data streams and rollover aliases** (`learn.one_table_each`): a family of rolled-over indices and an alias on all
  of them, an alias and its index, are one table, learned once; an alias on only part of a family (a write alias on the
  newest index) is told as a part of that table, never as a table of its own; a data stream is said to be one, with its
  hidden backing indices and the generations retention deleted. The exact documents and time range of every table
  (the profile's sample stopped at the first documents of each shard).
* **What is usual**: each service's usual day from the spans (spans a day, average and 95th percentile duration,
  errors, busiest hours) and from its latency histograms (median, 95th percentile, requests a day); the patterns its
  logs write every day. All labelled as a usual, never as a figure of a day asked.
* **The same events shipped twice** (the OpenTelemetry SDK and the container's stdout) found by sampling lines, said
  with both tables: never add the two.
* **One thing, several names**: the names an inventory gives as one thing, and the names of one service in two
  sources found by the pods or hosts they own (a sidecar in every pod, or two services on one host, never merged).
* **The system map from the data**: the calls the span tables show.
* **Metric types from the samples** when no metadata gives them: a count without "_total" that only increases, a
  "_count" that is a level; a Prometheus `instance` label written host:port related to the host fields of the logs.

What the agent does with it
* **compare_logs** reads a log table by its kind (its line, its level, or the level written in the line), accepts a
  family of daily indices as a table, and compares with the one earlier day left when retention kept no more.
* **system_links and records_about** also read what an inventory says the parts stand on (their nodes, a rack, a
  switch port): the change or the alert behind a failure below the services; the record tables' fields that name a
  part are searched.
* **list_alerts** also tells the alerts recorded in the data (an Alertmanager archive) that are still firing.
* Checks sent back once: a suspected cause confirmed on its timing alone ("was it the deployment?"); "what changed?"
  answered without the change records found; "the team" answered for all teams together; a question asked back before
  looking at a part the map knows; a follow-up reading every day while the chat asked about a period; SUM or AVG of a
  metric that only increases. "Failed" supports a status-code threshold and an error flag. "Last weekend" is a period.
  A summary asked at the end of a chat is not a new investigation. The work said aloud before a question asked back is
  not shown.
* describe_data matches a topic with the kind of each table; values shared with another database are told as values
  to match, not a join; `learn.classify_per_run = 0` gives no item to the LLM.

## 0.9.4 — 2026-10-04

Two candidates in one release: 0.9.3 (investigations that follow the inputs of late rows, long work that keeps its
results, answers given again or claimed and not done sent back) was measured and NOT released (its held-out
questions below 0.9.2's: right in both runs 60 of 75 against 65); 0.9.4 adds to it the general fixes of 21 failure
classes, found by tracing the misses of two probes written for the purpose (dev4, dev5: general failure
scenarios) and of the earlier measurements to their causes, each replayed on every stored query before it was kept.

Measured on 2026-10-04 with the frozen question sets and the model of 0.9.2's measurement:

* **Held-out questions** (75, sealed: never used to shape a change, opened only after the code was frozen): 0.9.4's
  first run **69 right**, 1 wrong but marked as unsure, **5 wrong without a mark**; 0.9.2's two runs: 69 and 65
  right, 5 and 9 wrong without a mark. The bar of this release was written before that run: at least 67 right and
  at most 7 wrong without a mark (0.9.2's mean per run). The rest of the measurement (the second held-out run, the
  main set of 156 questions twice, the 25 investigation scenarios) is still running; its results come with the next
  release notes.
* **0.9.3 was measured on all of them and not released**: held-out questions right in both runs 60 of 75 (0.9.2: 65),
  wrong without a mark in either run 12 (0.9.2: 9), main set right in both runs 141 of 156 (0.9.2: 142), although
  its investigations scored higher (1,875 points against 1,755 on the dev and test scenarios, 415 against 390 on the
  held-out ones).
* **Two probes of general failure scenarios** written for this release (62 and 27 questions; in-sample: their misses
  were traced to find the fixes below): 0.9.4 59/62 (twice) and 25/27, 0.9.3 56/62 and 22/27. They ran 0.9.4 before
  its last change (a count said in words supports its condition), which was replayed instead on the 4,765 stored
  queries: 9 conditions no longer flagged, none newly flagged.

Investigations
* **Rows late before they were ready get their inputs** (`agent.inputs_walk`, on): when `compare_groups` finds the
  rows late at a stage before they could run (waiting for their inputs, not for a slot), the inputs of the parts in
  its scope, two steps up the System map (what they depend on, read from, receive data from), come with its result.
* **And what those inputs' logs say** (`agent.inputs_logs`, on): the system calls `compare_logs` itself on the inputs'
  log table over the comparison's window, first where the change is concentrated (the pool the rows waited on), then
  everywhere, at most three calls: a new pattern ("<name> still waiting for its inputs after # min: <feed>",
  "commit to <database> took # s", "slow I/O on <share>") comes with the inputs; nothing new, one short line. On the
  stored scenarios of the simulated platform it brings the cause's own lines in three of the six where it fires and
  stays quiet in the others.
* **A pool's capacity blamed for rows that were not ready** is sent back once to follow their inputs (a pool cannot
  hold rows that are not ready).
* **`records_about`**: the changes, releases, restarts, alerts and incidents recorded on the parts an answer blames,
  over the days before the effect (every record table of the data dictionary, by its keyword fields and its text):
  the record behind the cause, not only the applications asked about.
* **The calendar of the days looked at** (`agent.calendar_facts`, on): the third Friday, the last business day of the
  month or quarter... when the team's knowledge literally speaks of such a day, comes with an investigation, with the
  effect the team documented.
* **Logs read everywhere while the change is in one place** (one pool) are read again there, once.
* **A comparison's result keeps 12,000 characters** (its findings, its stages, the rows outside its scope), and the
  system's notes after it reach the model whole (the result cut to make room, not the notes).
* **The calls of an investigation go to the work**: a turn that only keeps the work plan does not count against the
  calls (six at most); when the calls run out before the answer, the answer is what the plan's notes say was found,
  and what was not checked, rather than nothing; "the last calls" is said once.
* **Past its time** (`agent.answer_seconds`, 1,500 s), an answer answers with what it found: two more calls at most,
  the checks that would send it back mark it instead, and the work plan's notes make the answer if the model writes
  nothing.
* **Long work shortened early** (`agent.compact_at`, 24,000 prompt tokens, then half as many again): the older tool
  results are cut to their first lines with the work plan given again, long before the context is full (models read
  long contexts worse well before their limit).
* `agent.ledger_investigations` (on): with it off, investigations run without the work plan (a comparison of the two
  on the 20 incidents decides the default of the next version).

Answers (0.9.3)
* **An answer given again for a new question** (the previous figure repeated word for word, no tool) is sent back
  with a query made compulsory; so is a follow-up that asks for a new value and is answered with figures and no
  query.
* **"And its average latency, in seconds?"** after "which error code came up most often?" is a new question about
  that subject (its, their, son, sa, leur...), not the previous question again; when both readings are possible the
  answer gives the figure for both.
* **"And the longest one?"** keeps the unit the question before asked (minutes, not hours).
* **An action said done with no tool doing it** ("the chart is saved", "added to the dashboard", "the query is
  saved") is sent back to be done, not only marked.
* **osagg's refusal of a LEFT JOIN condition that keeps the empty rows** comes with a hint that writes the join (an
  inner join on the key, the right table's condition in WHERE, one aggregating query; never a hand-made list of keys).
* **"What share of those sales was refunded?"** with the part and the whole read from two tables apart is sent back
  once to count the part within those rows.
* **A SUM, AVG or COUNT over a join that repeats the rows** (the other table has several rows for the key) is sent
  back before it runs (`agent.join_check`, on; one probe query per table and key, kept 10 minutes).

Dates and periods
* **A field that holds days is shown and compared as dates.** Its learned range was shown at 02:00 (midnight UTC in
  Paris time) while osagg (0.2.10+) compares such a field as dates: answers copied the 02:00 onto their bounds and
  moved the period by a day (the 1st of the month left out; the 23rd read for the 22nd). Shown as dates now, a bound
  with a time of day on such a field is sent back once, and a right equality with a date is no longer refused.
* **BETWEEN or <= at the next midnight** on a field of days (which takes in that whole day) is sent back.
* **"last Monday", "on Monday", "lundi dernier"** name the most recent such day; the period check holds the query to
  it (a model counted a Tuesday).
* **A question about the future** answered with past figures says so first (sent back once, then marked).
* **A sum of nothing for a period before (or after) the data** says that the data does not cover it, rather than 0,
  also on a second date field of the index.
* **An open question** (why, is it usual) may compare its day with the days around it; for a count of that day a
  window of several days is refused and said so.

Queries
* **a OR b AND c** in a WHERE (AND binds first: the team's conditions on one branch only) is sent back before it runs.
* **A value the field never holds** (express as a value of the channel field) is sent back before it runs, with the
  field's values and the field that holds it (small vocabularies only; not in investigations, where looking a host
  up and finding nothing is an answer).
* **An average per day computed over the records** is sent back with both readings.
* **A column named for one extreme computed with the other** (MAX(...) AS min_...) is sent back.
* **A count said in words** ("more than one order", "at least twice") supports its condition: the check of
  conditions nobody asked for no longer sends back HAVING COUNT(*) > 1 for "more than one".

Follow-ups and grounding
* **A follow-up that keeps the previous period keeps the previous question's other conditions.**
* **A follow-up about a field the previous queries never read** gets a compulsory query.
* **"The ratio of the first to the second", "the former", "both of them"** refer to the answers before.
* **A value the question leaves out** ("cancelled trades left out") is met by any condition on its field.
* **The check of conditions nobody asked for** reads durations in words (an hour = 3,600 s), the ranks an inner
  query computes, and French words for a flag; a memory that applies "when the user says X" is no support without X.
* **A question back about which data to use**, when the value named is in one of them only, is sent back.

Actions
* **A chart is saved with the name the request gave**; "the chart has been renamed" or "the chart is now a pie
  chart" with no call is a claimed change (sent back to be done).

Pages
* **The top bar shows the supagent version.**

From 0.9.2: `pip install` on every host and restart (no schema change).

## 0.9.2 — 4 Oct 2026

Reliability: the answers were measured three times over (the 156 questions of the end-to-end suite, a held-out set
of 75 new questions written before any change, the investigation suite with 5 held-out scenarios), every miss
sorted by its cause, and each cause answered by a general mechanism, tested on the stored runs before an LLM run.

Measured against 0.9.1, two runs each on the same LLM server, by a rule fixed before the runs:
* the 75 held-out questions (written before any change, never studied one by one): right in both runs 65 (86.7%)
  against 56 (74.7%); wrong without a mark in at least one run 9 against 18;
* the 156 questions of the end-to-end suite: right in both runs 142 (91.0%) against 133 (85.3%); in-sample (the
  fixes come from that suite's misses), so the held-out figures are the ones that say whether they generalise;
* investigations (20 simulated incidents): the same points (1,755 each), one more solved (15 against 14); the 5
  held-out incidents 78 points against 65; about twice as long (the work plan's calls: see 0.9.3).

* **The work plan of a big request** (`agent.ledger`, on): an investigation, a question of many parts, several
  charts or a long request gets a plan the system keeps: the agent writes its tasks (`work_plan`), the system
  attaches what each tool returned to the task in progress, gives the plan back when the conversation is shortened
  and with the last calls, seeds an investigation's steps and one task per finding of `compare_groups`, and sends
  back once the tasks left, the findings the answer does not explain and the open step "what changed behind the
  cause". The chat shows it as a checklist; "continue" takes up the tasks left.
* **No invented names, times or figures**: a follow-up restating the chat without a query may not present names or
  times the previous answer does not hold; an answer that still gives figures, names or times no tool returned, or a
  query written and not run, is sent back once with a tool call made compulsory (`agent.force_tool`, on; the server
  must accept `tool_choice` "required"); a query written and not run is never an answer, even without figures.
* **Asked back, not guessed** (`agent.ask_unclear`, on): one thing named that several values match ("the options
  book"), or something never said at the start of a conversation ("the late ones"): one short question naming the
  candidates. Never for a name before a noun ("the <APP> jobs"), a noun before a noun ("the most job failures"), a
  value already said of any field the noun names, words that together name one value, or a day said elsewhere in the
  message (a first version asked back on three questions it should answer; on every stored message it now asks only
  where it should).
* **A follow-up's subject**: "how many trades of that desk were cancelled" keeps only the desk's conditions (the
  check of 0.8 added back the narrower ones of the previous answer and turned right counts into wrong ones), also
  when the previous answer only selected the desk ("which desk does the first one work on?").
* **A follow-up that names a value no query used runs its own query**: "And the flash PnL?" after the official one
  was answered from the chat, the official figure given as the flash one; a word of the follow-up that is a value of
  a field of the tables just read, used by none of the previous queries, question or answer, takes the restating
  exemption away (a tool call compulsory after the answer is sent back).
* **The period check sends fewer right queries back** (it dates from 0.7): a JOIN with the period on one of its
  tables passes without it on the others (the join keeps their rows of those orders); for a table whose time the
  words do not name, another date of the same event (ORDER_DATE for ORDER_TIME), or the date the answer it follows
  put the period on, counts; "that day" names its event's time; a time field that only says when the record was
  indexed (@timestamp) takes any of the table's own dates. On 7,091 stored queries, 113 refusals fewer, each of them
  on the main suite a false one; 16 of the 38 refusals of the stored investigations go.
* **A term defined as a relation between rows** ("the refunds of those orders"), said in the question and computed
  from the tables apart (no JOIN, no key IN (SELECT ...)): sent back once to link them on their key, by code
  (`agent.definition_links`, on).
* **Metrics**: "were there any restarts that day?" is a count of events, not of samples (the samples check knew
  only "how many"); a metrics query with no time condition that finds nothing says that it read only the backend's
  default window (the last 24 h) and gives the data's range, so that no "no data" comes from it.
* **The work plan keeps one task per step**: a step of the investigation plan rewritten in the model's words (its
  own details, no number) is that step (on a slow server the duplicates had a third of the calls go to the plan).
* **What a query shows by its own text**: two columns computing the same aggregate under different names are sent
  back before the query runs; a time of day read from hour buckets is sent back.
* **Saved charts**: "make it a pie chart" saves the change (Superset's `update_chart` writes an unsaved preview by
  default); a preview is never called a change.
* Dates and times given with a question are no figures (a made-up 43 passed at 10:43); what the model says about a
  check before its corrected answer is cut; a context too long no longer turns the request's template field off.
* `agent.definition_check` (a test, off): a term the glossary defines, computed another way, sent back once. On 202
  stored answers it flags 16 of 33 wrong ones but also 55 of 169 right ones: off.

From 0.9.1: `pip install` on every host and restart (no schema change).

## 0.9.1 — 3 Oct 2026

* **The interactions the logs show keep to their time, query by query** (`learn.interactions_logs_seconds`, 120): the
  step sends up to about 900 small queries per log table (an hourly sample of 14 days, then the patterns that
  state an interaction searched by a piece of their text); the time was only checked between two tables, so one
  table of a big or shared cluster could run every one of its queries. It is now checked before each query: the
  queries left are not sent, what was read is used, and the step's result says so with the number of queries sent
  (the simulated platform's log table: 729 queries for 14 days, the 18 dependencies between its applications found,
  none wrong; not timed on a large index). On a big or shared cluster, lower the time or switch the step off
  (`learn.interactions_logs`).
* **`compare_logs` counts line by line within its time, query by query** (40 s): the budget was checked between two
  patterns, each of a dozen queries.

Neither path is exercised by the end-to-end suite nor by the investigation suite: unit tests only (a budget that
runs out before the first query, and in the middle of a table).
From 0.9.0: `pip install` on every host and restart (no schema change).

## 0.9.0 — 3 Oct 2026

Investigations: a question that asks what is wrong and why ("today the night batch of the billing applications is
far behind, the runs take longer than usual: why?") is answered by finding what is really off, where, what that
depends on and what changed, and by checking the cause before naming it: the tables compared with their usual in
one call (`compare_groups`), the logs too (`compare_logs`: what they say that they do not usually), the System map
followed with each interaction explained (what to do when following it), the cause checked against the same rows
and the same time. See *Investigations* in the README.

* **The system around the question** is given with it, built without the LLM from the team's categories, the
  interactions of the System map and the catalog: the parts the question names, what each consists of, what they
  depend on, run on, read from, send data to and call (one step further for what they wait for), where each kind
  of part is in the data (the fields and metric labels of its category), how the tables join, which field holds
  the usual value of a measure, the health checks. A plain question that names a family gets what the family
  consists of (its applications), so that it is counted on the right values.
* **`compare_groups`** (new tool): what is unusual in a table, and where. One call compares **every measure** of
  the table over the question's scope with the same time of the 8 previous days that have data, in total and value
  by value for each field of few values (the ones asked, then the table's others): the rows, each duration against
  the field that holds its usual, each numeric field; for a business date, **the stages of its rows** (the table's
  time fields in their order: how many had reached each by that time of day, how long after the one before, how
  many were waiting and since when), the first stage clearly off said first; for each measure that is off, the
  field whose values hold most of the change on the fewest rows; and **the latest records of the related tables**
  (the catalog's joins: the changes of that application, the alerts of those servers; else the records that
  mention the value). Noise is kept out (small counts, averages over two rows, a status, a field the runs not
  started do not have yet); a new version is read against the history of the one it replaces. A business-date
  label of the scope (or the date itself) is read for each earlier day as that day's own business date, a weekend
  once. One measure can still be asked alone.
* **The days your team compares with** (`agent.compare_against`: yesterday, 1 week ago, 4 weeks ago; change them
  in the settings: N days, weeks or months ago, 1 year ago): `compare_groups` gives each figure that stands out
  on those days, says when a figure is as usual against the last days but far from an older reference day (a
  change older than a week: where, and since which day to look), and compares in full with the days a question
  names (`against`: "compared with three months ago"); `compare_to_usual` gives each series on them. Weeks and
  months are the same weekday; on a Monday, yesterday is the Friday. A figure far from the last days and the
  same as on the same weekday of the earlier weeks is said to be what that weekday is; and what stands out says
  since when it has been off (the days before that were already so, or new on this day).
* **`compare_groups` follows a lead once by itself**: when the rows wait at a stage on one value of a field (the
  runs of one pool waiting for a slot, the orders of one country not shipped), the same call says **who else is
  there** (`outside_the_scope`: the rows outside the question's scope that share that value during the window,
  against the earlier days and by the scope's own fields: more than usual, and whose) and makes **the same
  comparison over every row that has this value** (`the_rows_there`: what holds it, since when, the related
  records). `agent.compare_follow` (on). A stage that is off on its own after the first late one (the rows take
  longer once started) is said separately: a late start does not explain a longer run.
* **`compare_groups` on any table**: nothing in it is about one kind of system (a table, its time fields, its
  numeric fields, its fields of few values, the catalog's joins): orders or tickets are compared like runs.
  One call costs about a hundred small aggregations (about sixty more when it follows a lead), three at a time
  (`agent.compare_threads`), and stops reading fields after `agent.compare_seconds` (45). A scope written with a
  time (the rows since 01:00 today) moves with each earlier day; `a OR b AND c` is read with the alternatives of
  one field together; a condition that holds only while a row is in progress (a status) is left out and said; a
  reference day the data does not reach is said as such, with no figure of that day; when nothing stands out the
  result says to answer that.
* **What the waiting rows wait on is looked for outside the question's own fields**: rows that wait before their
  last stage (for a slot, a token) and stand out both on the application the question asked about and on a pool
  are followed on the pool (who else holds it), not on the application (outside the scope on it are only its other
  rows: a test campaign holding the production pool was never looked at).
* **The calls of an answer are kept for what is not yet known**: the same query once per day is sent back at the
  third (one query grouped by day, or `compare_groups`), and eight tool calls at most are run from one message.
* **A business date is the one of the day asked about**: `compare_groups` on a past day's batch (a window that
  ended days ago, the scope's label D-1) reads the label as of that day, and each earlier day's own from there.
  A time field given with the call that the connector computes from the business date is not taken for the time
  of the rows (the table's own is used, and said).
* **A column the connector computes is described by the connector**, never by the LLM: a business-date label
  that the LLM, shown a column with no value of its own, had described as "the status of a run" made the agent
  filter the label on states. The descriptions the LLM wrote of such columns are replaced at the next learning
  run (the ones an admin verified stay).
* **Every interaction of the System map explained, twice**: a short explanation (a few words, shown when the line is
  clicked: the map draws no text on its lines any more) and a long one, what to do when an investigation follows
  it (what to check on the other part, what a problem there does here). The LLM writes both with the interactions
  it reads in the texts (the sentence becomes their evidence) and, in the classification's new step *interactions
  explained*, for the others (an admin's, the older ones) from the two parts, the sentence and the Context: only
  what is empty, never over an admin. A click on a line (or its name in a part's panel) opens its panel; admins
  correct both there, in the new-interaction form and in To review. The agent gets the short ones with the system
  around a question, the long ones of the question's parts too, both from `system_links`. Schema 15 (`superset
  supagent init`): the links' long explanation, evidence and author; a sentence kept as an older link's note
  becomes its evidence.
* **Interactions the logs show** (`learn.interactions_logs`, on; no LLM): with the classification, the recent lines
  of each log table are read for the interactions they state ("still waiting for its inputs: A, B", "request to
  X", "commit to Y"): the part a line comes from (its application) tied to the parts it names, the kind read in its
  words; a pair seen on 5 lines and 2 days waits in To review with its evidence (lines, days, an example). A kind
  the map already has ties only the categories it ties there. On a simulated platform, from 14 days of its logs:
  the 18 real dependencies between its applications found, none wrong.
* **The classification right after the Context** (`context.classify_after`, on): each Context build (nightly, from
  the page or `superset supagent context --build`; `--no-classify` to skip) is followed by the classification,
  which reads what the Context wrote with the documents, the metrics and the data; the nightly learning leaves the
  categories to it unless a Context was already built that day.
* **`compare_logs`** (new tool): **what do the logs say that they do not usually?** The lines of a log table
  (application logs, batch logs, events: any table with a time field and a text field) grouped into patterns (the
  numbers, times, ids, names and quoted values left out; a list of names is one name), each counted against the
  same window of the 8 earlier days that have data: the **new** ones (2 lines for an error, 5 for a warning), the
  ones **far above usual**, the **rare** ones (there on fewer than half the earlier days, with the days they were
  there), the ones as frequent as usual **whose numbers are far from their usual** (each number by its place,
  named by the words around it: the same slow write, 40 s tonight against 8 s), what is **gone**, and what comes
  **every day** (no finding). Where the lines come from (the fields of few values; the names they hold, written
  back in the pattern when nearly all hold one), when, an example; the errors first, then the most lines. The
  patterns said are counted line by line in the database, with their first and last line and their places
  counted by field, so that a burst at the end of the window leans nothing; a big table stops counting after 40 s
  and says so. Scope and reference days as for `compare_groups`. The picture of a question names the log tables of
  its parts (*Their logs*), and the investigation steps read the logs of the parts that look wrong.
* **`system_links`** (new tool): what the System map says of any part: what it is part of and consists of, its
  interactions both ways, where its kind is in the data.
* **Five steps** for an investigation (the facts in one call; the reading of the stages: released late, waiting
  for a slot or running longer; why; the check of the cause; the answer with what was ruled out and what could
  not be checked) and **twice the calls** of an answer.
* **What an answer blames is checked**: a part of the system given as the cause must be tied to the question's
  parts by the System map (two steps) or by a result of the answer's own queries on them; else it is sent back
  once, then marked under the answer. A bare word of the map (a category of the catalog kept as a subject, with
  no description, part of nothing and linked to nothing: "memory", "cache") is no part: it is neither checked nor
  counted among the question's parts.
* **An answer thought aloud** ("Let me re-examine... Here's the corrected answer:") keeps what follows the last
  announcement of the answer, when a full answer follows it.
* **Investigation paths**: an investigation marked Helpful keeps its path (the kind of problem and of cause, the
  checks in order, what confirms the cause, what was ruled out), written generic by the LLM. It waits in To review
  with the answers marked Helpful; once an admin confirms it, the next investigations of that kind of problem get
  it, with the other causes found before for the same problem (one symptom, several known causes: the closest and
  the most often found with their steps, the others in a line). The last query of an investigation is no longer
  kept as an example or a learned answer.
* **Every answer marked Helpful keeps its path**, small request or big one (a count, an extract, a check, a
  confirmation): the data it used (the tables with the fields its queries name, the metrics with their labels) and
  its steps in their order, read from the answer itself (no LLM, no value of that one case: the dates, names and
  numbers of its queries are left out, the failed steps too). It is kept with the learned answer, shown in *To
  review* and in *Learned by the agent*, and given to the agent with the query for the next similar question. An
  answer that ran no query to keep (a health check, a comparison with usual, a comparison of groups) used to
  teach nothing: it is now learned as its path. An admin corrects a path in their own words before confirming it
  (*Edit*; emptied, it goes back to what the answer did), and what an admin wrote stays when the same question is
  answered another way. Like every learned answer, a path is given only to who may query its database.
* **The interactions your documents state are proposed for the System map** (`learn.interactions`, on;
  `superset supagent interactions`): the LLM reads documents, guides, Context pages and team notes next to the
  known parts they name and proposes how those interact, each with the sentence that says so, word for word. They
  wait in To review with their sentence; the map draws, and investigations follow, the approved ones only (the map
  says how many wait).
* **What is missing for investigations** (`superset supagent check-system [--question "..."]`, and for admins the
  System map page): what the agent knows of the system (the parts per category and where each is in the data, the
  interactions, the joins, the usual values, the health checks, the paths) and, in words, what it does not find;
  for a question, what the agent is given and the names nothing knows. No LLM, nothing changed.
* **The System map's display**: a click on a category's name folds its parts into one box and opens them again
  (the Open / Fold buttons are gone; any category folds); each viewer chooses the categories shown (a switch per
  category in the legend, a cross in each category's name: only the lines between what is shown are drawn; kept in
  the browser, for that viewer only); **full screen**. In *Edit*, an admin drags a category's name to move it
  with its boxes, and puts categories in **groups** drawn as frames (servers, resources and network under one
  name): display only.
* **Nothing the learning finds changes the categories before an admin approves it** (`categories.review_all`,
  on): the values read in the data's category fields and the categories the learning gave to the data's objects
  now wait in *To review* like the LLM's proposals (each says where it comes from; a category's values found in
  the data are approved together in one click); the values of what people wrote (a category on a catalog entry or
  a document) are used at once, as before. No value in use is merged, retired or changed by the learning: a
  proposed value that has the name of an approved value of another category says so (one click merges it), and a
  name the team already has under another category is not proposed again as a component. A subject may still
  share its name with a part. With `categories.review_all` off, the values of the data are approved at once, as
  before.
* **What you see on the map is chosen in a box where you type**: several categories and parts (a part with what
  it is part of, its parts and what it interacts with), in place of the *Everything* list of one part.
* **What each category is**: a description an admin writes in Categories or on the map, shown with the category
  and given to the agent (the system picture, `system_links`) and to the router with the parts a question names
  (`categories.about`).
* **Parts that look retired are proposed** (*To review*), never retired by the learning: a value read in the data
  that its category's fields and labels have not shown for `categories.retire_days` (14) days, seen so by two
  checks; any value, the ones put by hand too, that a text says was retired or decommissioned. *Retire* keeps the
  value, marked retired; *Keep* declines that reason.
* **"Part of" is chosen in a box where you type** (several values, the matches listed by the server): no list of
  thousands is loaded any more.
* **The classification at the size of a platform**: the values of a category read from the data are read once
  each, with where each comes from (which field of which indices, which label of which metrics), instead of once
  per metric that carries the label with a query per value (more than half an hour with thousands of metrics: now
  a second); such a category is no longer a list the LLM chooses in or adds to. The classification is a run of
  its own (*Classify now*, `superset supagent classify`) listed in the settings with its steps and its LLM use.
* **Backups of the knowledge, restored whole or by part**: one zip a day (`backup.enabled`, `backup.hour`, the
  last `backup.keep` kept, in `backup.dir`) with the categories and the System map, the catalog, the memory, the
  documents, the notes, the Context, the learned answers and paths, the descriptions of the data, the settings
  (never a secret; the vectors with `backup.vectors`). *Settings → Backups*: Back up now, Download, Restore… (the
  parts chosen are put back as they were, after the present state is saved in a backup of its own);
  `superset supagent backup | backups | restore`. Backups and restores are runs listed with the others.
* **The catalog**: a field that holds the usual value of another says `usual_of: <that field>` (index entries).
* **The router**: the *incident* route covers what is wrong now as well as a past period; the *technical* route
  offers `system_links` and gets the whole system picture. Any other question that names parts of the system gets
  what it names only (*What the question names*): a follow-up on a server's load needs no map of the platform
  (given the whole picture, the model answered such follow-ups from it without querying, in the end-to-end suite).
* **A memory that says when it applies applies only then**: the memories given with a question say that one
  written as "when the user says X" (or "for the desk Y") is no filter for a question that does not say X (a saved
  "when the user says BILLING, show only BILLING data" scoped "How many jobs failed yesterday?" to BILLING).
* **A query written in an answer and not run** is sent back to be run when the answer says what it returned ("the
  query returned no rows"), not only when it shows figures.
* **`check_health`: new, or every night?** Each breach says on how many of the seven previous days the same
  series breached the same check in the same window, is marked usual when it does on most of them, and the new
  ones come first: an alert that fires every night is not what changed today.
* **`promql_query`: a level with its usual.** A query of a few series gives each one what it was over the same
  window of the 7 previous days (`usual_avg`, `usual_max`, `against_usual`) and says in words whether these
  levels are their usual: a pool that is full every night is not what changed.
* **System map: the panel of a part with nothing under it** (most applications and servers) stopped halfway since
  0.8.0 (a page error after "Part of"): its interactions, *What touches it* and the admin's edits are shown again.
* **A tool call the server could not read** (a call that ran on to the token limit) is followed by a step of a
  quarter of `llm.max_answer_tokens` (2,048 at least): a second one does not cost as many minutes again.
* **Metrics**: `compare_to_usual` refuses a counter read as it is (it says to compare its rate or its increase)
  and says when a value far from its median is within what the earlier weeks differ by; "now" in the metric tools'
  times follows `agent.now` when an admin pinned it.

From 0.8.x: `pip install` on every host, `superset supagent init` once (schema 14 -> 15: three nullable columns of
`supagent_link`), restart (INSTALL.txt, *From 0.8 to 0.9.0*: what starts by itself, and the three statements to
go back to 0.8.2).

## 0.8.2 — 2 Oct 2026

The Data dictionary, from a first day of review on a real platform:
* **To review: a proposed value is edited whole before it is approved.** *Edit…* on its card (in place of Rename)
  has what the Categories page's Edit has: its category (subject, application, component, your own), its name,
  what it covers, its other names and what it is part of, then *Save and approve*, or *Save* to keep it waiting
  with what was changed. A name that exists already in the category it moves to makes one value of the two, with
  the parts chosen, approved when asked.
* **Saving an edit never takes away a "part of" the admin could not see.** The list of what a value can be part of
  fills after a request and held the first 1,000 values in the order of the categories' names: with a big category
  read from the data (servers), the subjects were not in it, and saving an edit of a value (Categories → Edit, To
  review → Part of…) then removed its subjects without a word. The list now has every category, the wider ones
  first (5,000 names at most); the save buttons wait for it; a part the list does not show stays as it is.
* **The AI-written descriptions of the data are no longer listed in To review** (tens of thousands on a platform:
  nobody approves them one by one). *Data → Browse → AI-written, not approved* shows them, to correct the ones that
  matter; the page's first line counts them without calling them to check.
* **Categories of your own are edited and removed** (Knowledge → Categories → *Categories and where their values
  come from*): *Edit* changes the name of one of yours (its values follow) and the field names of any; *Remove*
  takes one of yours away with its values and everything that names them (the items they were given to, the "part
  of", the interactions of the map, their places), after asking and saying what goes. Each category says how many
  values it has. A name of your own is shown as you wrote it (no "s" added: Infra, Monitoring).
* **The System map follows the categories by itself**: read again when it is shown, when the window comes back and
  every 20 seconds while it is looked at (once a minute for who is not an admin; never while an admin edits it; not
  after 15 minutes with nobody at the page, so that an open map does not keep a session alive); it says what a
  reading brought ("Updated:
  new part ..., 1 new “part of”", *Show* brings it in view) and outlines it for a moment. An admin sees every
  category, the ones with no value yet too (a category just added has its column, with "No value yet: add one in
  Categories"), and how many proposed values wait in To review (the map draws the approved ones). While it reads,
  the page says "Updating…".
* **The map answers fast on a big platform**: it read every metric with its statistics (seconds with tens of
  thousands of metrics) and looked all the documents up again for every value after each change; it now reads the
  two columns it needs, and keeps each value's explanation while the documents do not change.
* **Team memory: "Edit it in the catalog" opens the entry** that replaced the memory (it was a text, not a link).

No schema change: from 0.8.0 or 0.8.1, `pip install` on every host and restart.

## 0.8.1 — 2 Oct 2026

Two refinements of 0.8.0's checks, found by replaying them on the recorded answers of the end-to-end suite:
* **The number check accepts the time units said as written** (60 minutes in an hour, 24 hours in a day, 1,440 minutes
  in a day), as it does 3,600 seconds and the bytes of a GiB: 0.8.0 marked "more than one hour (60 minutes)" or "a
  24-hour target" with a check note when no result held 60 or 24. A number close to them (59, 61, 23) is still a
  figure to find in the results.
* **"its", "their", "son", "leur" refer to the answer before only with nothing before them they could stand for**:
  "What was its failure rate?", "And their notional?" do; "Which servers exceeded their memory limit yesterday?"
  is a question of its own (0.8.0 read it as a follow-up: the previous question's conditions could be pushed onto it).

## 0.8.0 — 2 Oct 2026

The pages:
* **Explanations behind an "i"**: the paragraphs that explained each part of the Data dictionary, the chat's drawers,
  the settings (each setting's text too) and the LLM usage page are behind an **i** next to the title: a click shows
  the text in a small card (a second click, Escape or a click elsewhere closes it). The tabs are bigger.
* **Learned by the agent** is a section of **Knowledge** (the old address `#learned` still opens it).
* **The catalog's "note" is "guide"** (documentation, runbooks, how-tos), so that it is not taken for the users'
  quick notes. The upgrade renames the entries, their history and their search pieces (the knowledge store too); a
  YAML or a call with "note" still works. Search → Kind: Guides or Notes.
* **Learned answers corrected before they are confirmed**: Edit (Learned by the agent, and To review) changes the
  generic question and the query; *Check the query* runs it with the admin's permissions (a few rows); a changed
  query is confirmed only if it runs. The former question and query are kept (Before the last change).
* **Where the data of the questions was: words added by hand** (an index or a metric of a database): stemmed like
  the questions' words, they never fade and a miss or a Not helpful never removes them (dashed chips).
* **To review**: the groups' titles stand out from the text; *Part of…*, *Merge into…*, *Rename*, *Change…* and
  *Edit* open a panel that their button closes again (one panel at a time on a card).
* **The Context as documentation**: the contents (functional, technical) on the left, the page on the right, a box
  that finds the pages by their words, the sources under each page; **Word (.docx) and PDF** of a page or of the
  whole Context (pure Python: nothing to install).
* **The System map** (Knowledge → System map, for every user of the dictionary, each seeing the parts that concern
  the databases they may query): the architecture as the categories describe it, one column per category, each part
  with what it does (its description, else the sentence of a document, a guide or a Context page that names it), a
  grey line to what it is part of, and the **interactions** an admin draws (depends on, sends data to, calls,
  reads from, runs on, triggers, monitors) as arrows; a big category folded into one box; focus on a part (what
  touches it). Admins: Edit to move the boxes (kept), draw an interaction, write what a part is, hide a part.
  Exports: PNG, SVG, PDF.
* **Documents and sites behind a sign-in**: a token (Bearer), a user and a password or app token (Basic), or a
  token in a header of its own, kept encrypted (Superset's SECRET_KEY), sent only to the document's own site (never
  after a redirect elsewhere), never shown nor logged. **Confluence** (a page and the pages under it, or a space;
  Data Center and Cloud) and **Bitbucket** (a repository's text files, documentation first; Data Center and Cloud)
  are read through their APIs; other sites as web pages. Each page is cut in its own pieces for the agent's search
  (words and meanings, in the knowledge store when PostgreSQL has pgvector, pg_textsearch, pg_trgm), with its
  address: the agent names the page. The table says how many pieces each document has in the search.
* **The chat panel on Superset's pages floats**: a button switches between docked (the page narrows beside it; the
  left edge, or the arrow keys on it, set its width) and floating (moved by its title bar, resized from any edge or
  corner, over the page: the charts do not move). Place and size are kept in the browser. Docked, it leaves the page
  900 pixels at least (a dashboard's header needs about 850: below, its charts would go under the panel); dragged
  further, it says to float it; in a window too small for both (under 1,220 pixels) it floats.
* **What cannot be undone is confirmed**: every delete (a chat, a memory, a note, a document, a catalog entry, a
  learned answer, a word of a table, a category, an interaction) asks in a small card next to the button what goes
  with it; Cancel, Escape or a click elsewhere keeps everything.

The agent:
* **The subjects of a chat**: a follow-up ("and on the 23rd?", "which one had the most?", "in hours please", a reply
  to the agent's question) is given its subject's messages from the start (the first exchange, the ones in between
  shortened, the last ones in full); a question about other data starts a new subject without the earlier messages;
  a question about an earlier subject's data goes back to it. Decided from the words, the named values, the tables
  each subject read and the question needs; the LLM is asked in a short call only when that cannot tell; not sure:
  the same subject. The chat shows a thin line where a subject starts or comes back. `agent.subjects=false`: the
  last exchanges, as before.
* **A follow-up for another day is answered for that day**: "And on the 23rd?", "Et le 23 ?", "And the day
  before?", "la veille" are read from the day the questions before named. Such a follow-up gets its own query, with
  the previous question's conditions, and the period check reads the earlier question with the new day in its place
  (its "shipped", its "during the night" kept): the 23rd's query was refused as "not 22 September", and the 22nd's
  figure came back. With no day before ("And the 2nd?" after a ranking), it is no day.
* **A month is a month's name**: "the top 5 markets", "3 decisions", "10 junior" named a day (5 March, 3 December,
  10 June) for the period checks of queries and charts and for the answer checks.
* **A follow-up answered without a query restates the previous answer only**: its numbers must be in that answer;
  one found only in an older answer of the subject ("10,000", a limit) no longer passes for a new figure ("What was
  that book's VaR?" was answered with it): the answer is sent back for a query.
* **The number check no longer takes 59 to 61, 24 or 1 for "found"**: the unit constants (3,600 seconds in an
  hour, 86,400 in a day, 1,024 bytes) ground only themselves, as written; converted, they made such numbers of any
  answer pass ("61 trades booked by voice", made up, was not sent back).
* **A query written in the answer instead of run** (with figures no query gave) is sent back with that reason: "call
  execute_sql with it"; still not run, the answer says no query ran.
* **"No such field" is looked up first**: an answer that says the data has no such field or value while no tool was
  called is sent back once to look it up (describe_data: the fields and their values; a value may be in a field with
  another name), follow-up or not. A wrong "there is no such field" in a chat's earlier answer was repeated by the
  next ones.
* **Metrics: "how many" is a number of events**: a query that adds up `rate` (per-second rates) for a "how many"
  question, or counts the samples of a gauge (a counter exported as a gauge, such as the kernel's OOM kills), is sent
  back once with the right form (`SUM(increase)`, `SUM(INCREASE(value))`, `COUNT(DISTINCT label)`); sent again
  unchanged, it runs.
* **Follow-ups keep their context**: "What was *its* failure rate?", "their", "son", "leur" refer to the answer
  before: a short question with such a word and no value of its own stays in the subject, whatever tables its other
  words make the resolver guess (it was taken for a new subject and lost what "it" was); a question the subjects find
  goes on from the last exchange with nothing of its own ("Which error code came up most often?") is read with the
  previous question and keeps its conditions; "that day", "ce jour-là" are the day named before; a short question with such a day ("Compare with the day
  before.") stays in its subject ("the ones delivered
  that day": the period on the delivery time); "in total", "overall", "au total" take the whole, not the previous
  answer's part.
* **"Back to …" has the scope of the question it goes back to**: the last answer's conditions are no longer pushed
  onto it ("Back to the September returns: how many were refunded?" after a question about one return reason was
  counted for that reason only).
* **The words of a subject**: words that start like a time word ("events", "declined", "market", "main",
  "maintenance") are no longer left out when the subject of a question is decided.
* A value the question names is kept when the query writes its table as a pattern (0.7.1).

Upgrade: `pip install` and `superset supagent init` (schema 13 → 14: new nullable columns, the guides renamed);
see INSTALL.txt. A fresh Superset 6.1.0 installed from PyPI today needs three pins (INSTALL.txt).

## 0.7.1 — 2 Oct 2026

* **A value the question names is kept when the query writes its table as a pattern.** A production answer to
  "the application X's KO errors of D-1, by category" queried `"<index>*"` while the dictionary knows the index as
  `"<index>"` (an alias, a family of dated indices): the checks looked the table's fields up by the exact name,
  found none, and the query that left the application out was not sent back. A query's table written with `*` now
  reads the dictionary's indices it matches (and a dated index the dictionary's pattern that covers it), for every
  check that looks fields up: the values the question names, the team's rules, the periods.
* No table change: `pip install --upgrade` and a restart.

## 0.7.0 — 1 Oct 2026

* **Notes**: any user writes one in seconds (what a meeting decided), for the team or for themselves: the chat's
  Notes button (search, pages, edit), `/note ...` or `/mynote ...` in the question box (saved without the LLM),
  Data dictionary → Knowledge → Notes. The agent finds them (the knowledge search; `search_notes` with words and
  days), always with their author and day, as not verified: never a team rule, never the source of a query's
  condition. An admin pins a team note or makes a catalog entry of it. Table supagent_note.
* **The agent as a notes assistant**: asked in the chat, it reads (`read_note`), writes (`add_note`: the team's,
  or personal when the user says so), adds to or changes (`change_note`, `undo` back to the version before) and
  deletes (`delete_note`, only in its answer to the user's yes: a call in the turn the deletion is asked is never
  run) the notes the user may change, as that user. Each note keeps its earlier versions (`versions`, 20). A
  request about notes gets the notes tools only; an answer that says a note was saved, changed or deleted with no
  such call is sent back, then replaced by what is true (the lab's LLM wrote "has been deleted" without calling
  anything). "Note for the team: ...", "Make a personal note for me: ...", "Add a note: ..." are saved at once,
  without the LLM, like `/note`; the call in the answer to the user's yes is the confirmed deletion.
* **The charts and dashboards looked at every night** (`charts.scan`, with the Context build): each chart's last
  full day against the same weekday of the four weeks before, per series, through Superset's chart data API as
  the learning user (high, low; data that stopped is said as such; a few events are not unusual; charts left out
  say why); what each chart shows in words (LLM, cached); a Context page per dashboard. The agent's
  `chart_anomalies` answers "anything unusual on the X dashboard?" for the charts the user may see (with
  row-level security, a look now as them). Gentle on the databases: `charts.max_requests_per_minute`, a database
  answering it is overloaded is left for the next night. `superset supagent charts`. Table supagent_chart_scan.
* **Where the data of the questions was** (Data dictionary → Learned by the agent): one row per table, the words
  that led there (one that also led to other tables and databases says so), the answers and the Helpful among
  them; a search box, a database filter, pages; Wrong (admins) takes a word away from a table.
* **Data dictionary → Search lists everything found**, not the 12 best: every piece the search finds (at most 500,
  the first ones in the order the agent sees them), 20 per page, with the count. Each name is a link to where the
  item is read or edited: a chart or a dashboard opens in Superset (new tab); an index, a metric, a catalog entry,
  a note, a team memory, a document, a Context page or a learned answer opens in the dictionary's side panel, at
  an address that can be copied or bookmarked (`#open/<item>`, opened only for a user who may search it).
* **Categories by hand** (Data dictionary → Knowledge → Categories, admins): a value is added to a category
  (subject, application, component) with its description and other names, used at once; one that exists is said
  so, a retired one comes back. **Edit changes the category itself**, not only the value's text: a value moves
  between subjects, applications and components with its items (where the other category has that value
  already, the two become one, as a merge; a rename onto an existing value merges too, where it failed before).
  The aspect (functional, technical) stays fixed.
* **A value can be part of several others** (the user's example: a jvm of two applications and four components):
  when it is added or with Edit → Part of (Ctrl or Cmd + click for several). The list says what each value is
  part of; the items of a value count as about each value it is part of (a note on the jvm is found for both
  applications); a merge keeps what each value is part of.
* **The learning says it too**: a new value the LLM proposes (from the metrics, the data, the notes, the
  catalog, the memories) comes with the known values it is part of, approved with it, and, when it names a
  known value, a one-click "Merge into" that value; what the texts say about known values ("the posting engine
  is part of LEDGER") waits in To review → Categories part of others (Approve, Reject).
* **Categories of your own, read from the data** (Categories → Categories and where their values come from):
  besides subject, application and component, an admin adds categories (server, environment, team...) and,
  for any of them, the field names its values are read from (`categories.fields`, e.g. `server:
  ^(host|node|server)$`). The learning makes their values approved values with where they come from ("field
  NODE of jobs-*"); the LLM classifies into them too. Two such fields of one index show which values go
  together (the profile's sample): proposed as "part of" (an application above its servers) in To review, never
  applied without an admin (a rejected one is not proposed again). Settings `categories.custom`,
  `categories.fields`, `categories.max_values`, `categories.relation_min_docs`.
* **System map** (Categories → System map): the system as the categories describe it, each value under what it
  is part of (a value of several under each), with the items about it that exist now by kind; a metric removed
  or a note deleted is no longer counted, and a value whose items are all gone says so.
* **To review**: a decided item leaves the list at once (it stayed, green, until the page was read again); a
  value merged into an approved one counts its items at once (they waited as proposed). Besides Approve and
  Reject, **Change…**: a "part of" suggestion approved with only the values chosen (or others; the rest is not
  proposed again), an item's category moved to another value, a new value approved with what it is part of.
* **Nothing the LLM finds is used before an admin approves it** (`categories.review_all`, on by default, a change
  from 0.6): every category it gives an item and every relation it finds between items waits in To review, even
  the ones it is sure of; until approved, the router and the search do not use them. Values and their "part of"
  relations always wait. `categories.review_all=false` gives the 0.6 behaviour (what it is sure of, on approved
  values, used at once).
* Fields named `component` or `module` now feed the component category (`categories.fields`); before, a field
  named `component` fed the application values.

* **Reliability on a second subject.** A retail lab (orders and payments, deliveries, returns, customer care) and its
  benchmark (25 cases, two wordings, split before any run). What its held-out half found, fixed:
  * **The time the question names is the time of its period**: "parcels shipped on 17 and 18 September" counted on
    the delivery time, "tickets opened" on the first response time. The classic check sends back a query whose
    period is on another date field than the one the question names; the governed plan's period takes that field
    (`Period.field`). Two named days ("17 and 18 September") are a span, not the second day.
  * **An index's time field is its dataset's main time column** when the team chose one in Superset (the learner
    took the first date field by name); indices learned before take it at the next learning run.
  * **A rule's condition is read its way and on the data it names**: "Orders of the channel TEST (CHANNEL =
    'TEST') ... never count them (CHANNEL <> 'TEST')" was applied as CHANNEL = 'TEST' (the governed pipeline counted
    the test orders only); now the operator a rule writes decides, else the words of its sentence before or after
    the value. "Exclude cancelled trades (STATUS = 'CANCELLED')" no longer goes to other tables with a CANCELLED
    status. A condition code added from a rule never stands for one the question asks for ("failed at payment"
    planned without the failed condition is sent back).
  * **A follow-up keeps the previous question's conditions** (classic): "... show me only <app>" after an
    answer counted with a business-date label added the application and dropped the label. The previous
    answer's conditions on a table queried again, that this answer's queries lose and the message neither
    changes nor removes, are sent back once, then said under the answer. "Make it in your memory", "when I say
    X ... you should know" are learned like "remember".
  * **A value the question names is in the query** (classic, as the governed plan already checked): "How many web
    orders did we sell" counted every channel (no 'WEB' in its query): such an answer is sent back once, then
    marked; a value said before the table's subject ("test orders") is named in both pipelines; "UAT included"
    is not a filter.
  * **Governed answers**: the top N asked is the whole answer (it said "the results only show the first rows"); a
    count has no unit ("count of rows, in seconds"), nor a sum one the dictionary does not give ("in percent").
  * **A day said as `DATE '2026-09-22'`** (or a midnight `TIMESTAMP`) on a date field stored with a time finds
    nothing: sent back as `= '2026-09-22'` already was ("LYON orders of 22 September": 0 instead of 136).
  * **No figure for the future**: "Forecast tomorrow's orders" got "~411 orders" (the mean of four Fridays); the
    data tell what happened: past figures as past figures.
  * **Status questions read the nightly look first** (`chart_anomalies`, then the live checks).
  * **Investigations, generic**: the question's own data first, then what people said about that time (the
    team's notes, the documents), the systems' health only for systems' data (the instructions named the jobs
    index and the servers: "why were deliveries late" went there); two calls before the end, the agent answers.
* **A second, independent computation** (test, off: `agent.cross_check`): when the classic agent answers with
  figures from its own queries, the governed pipeline computes the same question its own way (its plan, queries
  built by code); when its figures differ from the answer's headline figures, the answer says so with the other
  figures. Costs the second computation's time (`agent.cross_check_seconds`, 180 at most). Measured on the lab's
  112 labelled answers: it caught 4 of 21 wrong answers and questioned 12 of 91 right ones; it stays off.

Upgrade: `superset supagent init` (schema 13: supagent_note, supagent_chart_scan; columns supagent_facet.parents,
supagent_facet.suggested, supagent_facet.origins).

## 0.6.0 (2026-10-01)

The release of the 0.6.0 test versions: the code of 0.6.0b7 with one fix, found by rehearsing the upgrade from
0.5.4 on a copy of the lab's database owned by an ordinary role (not a superuser, as Superset's database user is
as a rule):

* **The knowledge store with a database user that is not a superuser**: it read `shared_preload_libraries`, which
  PostgreSQL shows only to superusers and `pg_read_all_settings`; the store was then never built (`init` said "not
  used (no pgvector, pg_textsearch or pg_trgm...)" with the three there) and the search of 0.5.4 kept answering.
  Now read where PostgreSQL leaves it out instead of failing; when it is not shown, `store status` says to check
  it as a superuser. `init` prints the store's real error, if any.

What 0.6.0 brings, by test version below:

* **The router (MOA)** (on; `agent.router`): the kind of work each question needs, from its meaning, the knowledge
  it touches and the routes people confirmed; nothing in it is about one business.
* **The Data dictionary redesigned**: To review, Knowledge (the catalog, team memory, Context, documents and sites,
  categories: moved from the Settings page), Data, Learned by the agent, Search; saves answer at once.
* **Categories of the knowledge** (`superset supagent classify`, daily) and **the learned items ranked by the
  discussions**.
* **The knowledge store in PostgreSQL** (optional: pgvector, pg_trgm, pg_textsearch; `superset supagent store`),
  with each user's chats and **a search box for them**.
* **A cross-encoder reranker** (optional, off: `rerank.url`).
* **The governed pipeline** (optional, off: `agent.pipeline = governed`) and other MCP servers as sources
  (`supagent[graph]`).
* The fixes the domain benchmark (PnL, risk, pricing, trades, reports) found: team rules only where their value
  can be, dates said as days on timed fields, NaN results saved, a stuck LLM call not waited for twice, qualified
  counts.

Upgrade from 0.5.4: INSTALL.txt, "Upgrade from 0.5.4 to 0.6.0" (6 new tables, schema 9; checks of PostgreSQL
before; a rollback to 0.5.4 needs no restore).

## 0.6.0b7 (test version, 2026-10-01)

* **An LLM that does not answer in time is not asked again**: a read timeout was retried, so one stuck call of the
  governed plan held the answer 2 x llm.timeout (half an hour on the lab). Quick steps have their own bound: the
  router 60 s, the decider's choice 120 s, the plan 180 s; then the normal way (the classic agent) answers.
* **A count the question qualifies needs that condition**: "How many jobs failed" planned without a condition on
  the field that says FAILED counted every job (the lab, once its glossary term was missing: all 73,769 jobs said
  "failed"); such a plan is sent back with the field and its values.

## 0.6.0b6 (test version, 2026-10-01)

* **An answer whose results hold NaN is saved** (a sum over no row): PostgreSQL's JSON refused the whole row and the
  answer was lost ("The agent could not answer"); NaN and infinities are stored as null. SQLite (the tests) took it.
* A condition the planning model copies from a team rule follows the rule's limits, like the ones code adds: not on
  a step grouped by its field (per BOOK), not where its value cannot be.

## 0.6.0b5 (test version, 2026-10-01)

Found on the domain benchmark's dev half with 0.6.0b4:

* A rule's condition does not concern a table where its value cannot be (BOOK = 'ALL' on an index whose books are
  all known and none is ALL); the words every rule has ("not", "unless"...) no longer pick its tables.
* Governed plans: a day said as an equality on a date field (COB_DATE = 2026-09-23) becomes the step's period or
  that day's range; a code is not said by a part of another code ("FX_OPT_G10" does not say the desk FX_SPOT; both
  pipelines); a question back ends with its question, its options first, so that the reply is read as its answer.

## 0.6.0b4 (test version, 2026-10-01)

Found by the domain benchmark (PnL, risk, pricing, trades, reports) on 0.6.0b3:

* **A team rule applies to the data it is about**: a rule on a field (BOOK = 'ALL', "the VaR of a desk") was
  added to every table with that field (PnL, trades), which then found nothing. A rule now concerns the tables
  carrying its distinguishing subject (VaR: the risk index), and a query or step per that field (per BOOK) never
  gets its filter. Both pipelines.
* **A date alone on a date field with times** (`"TRADE_DATE" = '2026-09-23'` on dates stored at 00:00 UTC, or
  with real times) matches nothing: the classic agent's query is sent back once with the day's range.
* A unit the model puts on a measure that nobody asked for (a PnL "in percent") is removed by code.
* A governed step that fails (a learned count ">=200" read as a number crashed the plan's check) hands the question
  to the classic agent instead of ending the answer in an error; such counts are read as "at least".

* The knowledge given with a question names each piece's application and subject; the categories list the most
  used first; a one-letter code is not an application; no near-spelling search in a store built without pg_trgm.

## 0.6.0b3 (test version, 2026-10-01)

**The router (MOA)**: before each answer one short LLM call chooses the kind of work a question needs
(functional, technical, incident, charts, observability, infrastructure), from its meaning, the knowledge it
touches (with its categories) and the routes people confirmed; the route gives the knowledge of its kind first,
its tools and a short instruction; not sure: the normal way. Nothing in it is about one business. It learns only
from confirmed answers whose execution followed the route; the same question's examples never decide alone
(two agreeing, or an admin's route decision). Lab, held-out half: 82% routed right cold (57% with the first
definitions), 88% with examples, 83% with a wrong example (31%).

**The Data dictionary redesigned**: To review (what waits for an admin, each item with its actions), Knowledge
(catalog, team memory, Context, documents and sites, categories: moved from the Settings page), Data, Learned by
the agent, Search; deep links. **Saves answer at once**: the agent's search follows in the background, the page
says when it is up to date (lab: 0.03-0.5 s instead of 0.8-1.6 s).

**Categories of the knowledge** (`superset supagent classify`, daily): functional or technical, subjects,
applications, components, and the relations between items, by the LLM; an admin reviews only the new values, the
unsure tags and the same-as relations.

**What the agent learned is ranked by the discussions**: the items each answer was given, the tables it read, the
learned queries it ran again (worked or not), and what people said of those answers; the learned answers proposed
follow it; the Learned tab is sorted by it with its reasons.

**A search box for the user's own chats**; **a cross-encoder reranker** for the knowledge search (optional,
`rerank.url`, fails open).

Upgrade: `superset supagent init` (tables of schema 9: categories, tags, relations, uses).

## 0.6.0b2 (test version, 2026-09-30)

**The knowledge store in PostgreSQL** (pgvector, pg_trgm, pg_textsearch; `superset supagent store ...`): the search
runs in PostgreSQL, by words (BM25), near spellings (a name or a value typed with a typo) and meaning (an HNSW index:
no vectors in the processes' memory), the ranks fused, with the user's permissions applied inside the queries. It
also keeps each user's chats (the tool `search_my_chats`, their own only) and the routes people confirmed (the
governed decider's `neighbors` votes; near spellings as `spelling`). Derived and rebuildable: a schema of its own,
built by `init` when the extensions are there, `store rebuild|sync|wipe|status|search`, `search.store = off` to go
back at once; its connections are autocommit and closed after use. pg_textsearch before 0.6.1: see the README (a
ROLLBACK after an error can fail in sessions that loaded it; do not preload 0.5.x).

**The governed plan counts what the question names**: a value of the data it names (BILLING, UAT, a server) is a
condition or a group of the plan, a glossary term it uses is counted as the glossary defines it, a unit it asks
for (in GiB, in minutes) is on a measure and converted by code, and a time bucket only when it asks for one (per
hour, daily, when...); no total of rows a query cut; an explanation that does not say the knowledge gives the
knowledge's own text; explore links, SQL Lab and questions about earlier chats go to the classic agent.

## 0.6.0b1 (test version, 2026-09-30)

**A second way to answer: the governed pipeline** (setting `agent.pipeline = governed`; `classic` stays the
default, so installing this version changes nothing until an admin switches it). In the classic pipeline the
model writes SQL and checks read it afterwards. In the governed one the model never writes a query:

* **the decider** chooses the knowledge a question needs before anything else: candidate tables (an index or a
  metric in one database) from the dictionary itself (names, descriptions, synonyms, associations, the values the
  question names, the database, chart or dashboard it names, the learned answers, the team's charts), ranked by a
  small learned gate (readable weights, learned only from answers a person confirmed: Helpful, an admin's
  confirmation, the reply to a question back; bounded around the defaults); one LLM call then chooses among the
  best ones and says what is ambiguous or missing; the chosen tables are given in full (fields, labels, values,
  units, verified or AI-written descriptions) with the team's rules on their fields, the glossary terms, the notes
  and learned answers;
* **the plan**: one LLM call fills a typed plan (tables, measures, groups, conditions, period, top N). Every
  condition carries its source (the question's own words, the chat, a knowledge item, an earlier step); code checks
  it: a condition nobody gave, a period that is not the question's, a limit nobody asked for, a value the data does
  not have, a counter averaged, a unit it cannot convert, are sent back once; the team's rules are added by code
  (not when the question asks for their value);
* **the queries are built by code** from the plan (OpenSearch and Prometheus), run with the user's permissions
  (execute_sql);
* **the answer** is written from a figures sheet made by code; its numbers are checked against the results; code
  adds how it was counted ("failed jobs in jobs (database 1) · STATUS = FAILED (you said "failed") · ENV ≠ UAT
  (the team's rule ...) · 23 Sep 2026"), a value that is not in the data, a period outside the data;
* questions back, answers from the knowledge alone, and "the data cannot answer" are kinds of plans;
* chart, dashboard, e-mail and export requests, status questions ("is everything normal"), questions for another
  MCP source, and a question no valid plan could be written for go to the classic agent (the steps say which way).

The pipeline runs as a LangGraph graph when `supagent[graph]` is installed, else the same steps in order.

**Other MCP servers as sources** (setting `mcp.servers`, needs `supagent[graph]`): their tools are offered to the
agent (named `<server>_<tool>`), indexed as knowledge (the decider routes questions to them), run with the
server's own headers (`{username}` replaced); a tool that changes something runs only when an admin allowed it
(`allow_write`); `roles` limits a server to some users.

Also: a metrics database whose live list of metrics failed is not asked again for a minute (a Mimir outage no
longer costs every question a timeout); `superset supagent ask --pipeline governed|classic`.

Install and roll back: see INSTALL.txt. The new table (supagent_route: what the decider showed, chose and read for
each answer) is ignored by 0.5.x.

## 0.5.4 (2026-09-30)

* The same code as 0.5.3, published under a new version number. Everything below 0.5.3 applies.

## 0.5.3 (2026-09-30)

**No condition of the model's own.** Every condition of a query (WHERE, FILTER, CASE, HAVING, PromQL
matchers, a saved chart's filters) must come from what was said: the question and the chat, the team's
rules and words (glossary), the memory, the documents, notes and learned answers found for the question,
the formulas of the instructions (`mode <> 'idle'`), or the rows an earlier query of the same answer gave
(the 3 servers with the most failures, then their CPU). In the lab the model counted "late" jobs among
the successful ones only (288 instead of 337) and "jobs over 45 minutes" from the 60-minute bucket; both
passed every check. Now such a query is sent back before it runs, once per condition: sent again, or in
another query of the same answer, it runs and the answer says so ("this answer counts only STATUS =
'SUCCESS', a condition the question did not ask for"); a histogram bucket (`le`) sent back comes with the
reminder that it counts up to its bound only (no estimate between buckets). Words say values in other
words ("failed" FAILED, "errors" FAILED, "production" PROD, "5xx" '5%', "45 minutes" 2700), the
dictionary's lists of values are not a source (every status is in them). Not checked: open questions
(what is happening, why, is it normal), queries that only list values, dates and times (the period
check), IS NULL, comparisons with 0. Replayed over node3's latest 800 stored answers (1,077 queries with
conditions, the lab's rule and SLA note in place), it sends back queries in 5 answers: the two invented
conditions above, position labels used for a calendar date, and 2 answers whose values came from a result
the replay only had cut to 4,000 characters (the live agent reads it whole). Values an earlier query of
the answer found count when that query gave figures or was filtered (the applications that failed today),
not a bare list of values (every status).

**Every way an answer ends gets its checks.** Out of calls, the model's last summary had no check of its
numbers, rules or conditions, and an empty answer's fallback (the last result) none of the rules and
conditions: they now get the same notes as any answer.

**An answer going round in circles.** In the lab a long report ended with the model writing its working
notes again and again ("I will now write the response. One final check: ...") until the server's limit:
174,000 characters shown to the user after 17 minutes. Such an answer (the same block of lines a third
time) is now sent back once with the loop cut out of the chat, then cut where it repeats and said; one
LLM answer has at most `llm.max_answer_tokens` tokens (8192; with `llm.thinking`, four times this; 0: the
server's own limit). A short first paragraph where the model says it will now write the answer ("Now I
have all the numbers. Let me write the summary:"), with no figure in it, is left out.

**A LIMIT read as a count.** A query grouped by four columns with LIMIT 100 gave 100 rows, and the answer
said "100 failed job runs" (358 in fact), unmarked: 100 was "from the query". Such a number (the rows a
query's own LIMIT let through, written as a count, not asked for, not a value of the result) is now sent
back once, then marked. And a small result cut by its own LIMIT kept the column totals but lost the note
saying it was cut (the totals were then read as those of every row): the note stays, and says the totals
are those of the rows shown only.

**A plan instead of the work.** Asked to change a chart, add it to a dashboard and e-mail it, the model
answered "I'll do this in three steps: 1. ... 2. ... 3. ..." and called no tool; the check of announced
steps read only the last sentence. An answer that is only a list of steps it will take is now sent back
once, like an announced step.

Also: the total of the rows a sentence names ("BILLING and PAYROLL account for 871") is read as from the
results when it is the sum of those rows in one column of a result (it was marked as made up when the rows
were not the first ones of the result).

## 0.5.2 (2026-09-30)

* A short follow-up that asks for something new ("And on 22 September?", "The CPU of srv-amer-002
  yesterday.") is no longer read as completing the previous question, nor answered from the chat's
  results without a query: 0.5.1 could answer "And on 22 September?" with the number of the 23rd,
  unmarked. Such an answer, still without a query after the reminder, is marked.
* "database 4" names a database; a bare "base 4" no longer does.

## 0.5.1 (2026-09-30)

Checks that run **before** a query or a saved chart, instead of after the answer (a model told
afterwards often keeps its answer; a call sent back before it runs is written again). Each sends the
call back with what to change, every reason at once. Sent again unchanged, a call left out of a rule,
a period or a counter runs (the question may mean it; a rule left out is then marked in the answer);
a call on another database never does (it is read only when the question names it: its name, or
"database 4").

* **The team's rules**: a query or a saved chart on data that has the field or label of a filtering
  rule ("Exclude the UAT environment (ENVIRONMENT_TYPE = 'UAT')") and does not use it, with the
  condition to add (`"ENVIRONMENT_TYPE" <> 'UAT'`, a chart filter, a PromQL matcher). Also the SQL of
  e-mails, SQL Lab saved queries and `compare_to_usual`.
* **The right database** when the same index or metric is in several (two OpenSearch clusters, a DR
  replica, one Mimir reached directly, federated and through a gateway): the database the question
  names (its own words next to a word for a database, its whole name, a tenant only it has), and the
  database of the charts and dashboards the question or the chat is about (an id, a link, a title,
  or read by a tool of the answer). In the lab, questions about the dashboard of the gateway's
  tenants were answered from the federated database (same metric, other data).
* **The question's period**: a question with a date or a period needs a filter on the time of the
  data (the index's time field, `ts` of metrics), not on business dates unless it speaks of them;
  one whole day needs the whole day, a span of days ("the week of 14 to 20 September") exactly those
  days (in the lab: `POSITION_LABEL = 'D-1'` for "on 23 September", a chart of "23 September" built
  on 00:00-06:00, a week ending at 06:00 the next day).
* **Counters counted as samples**: `COUNT(*)` on a counter, histogram or summary of a metrics
  database counts samples, not requests or errors (in the lab: "66.67 % availability, 2,880 errors"
  that were sample counts, and "201,600 jobs over 45 minutes" from a histogram bucket); the call is
  sent back with `SUM(increase)`.

Also:
* When the same index or metric is in several databases, "Where the data is" names the one to use and
  why: `agent.preferred_databases` (new setting, names or ids in order), then the catalog's metrics
  database, then the database the team's charts use for it (before: the lowest score, then the
  catalog, then the lowest id). Chart and dashboard pieces of the knowledge name their database.
* A value the question names that is in several kinds of data (an application of the jobs index and a
  label of HTTP metrics) is shown with where it is when the question does not say which; the answer
  says which one it took, and when it read only one of them and does not name the other, a line under
  it does ("Not read for this answer: BILLING_API is also a value of the label application of 10
  metrics ... Ask if you meant that data."). The lookup reads one label per name, not every metric's.
* A reply to the agent's question back ("The failed jobs.") comes with the question it answers, and so
  does a short reply that completes the previous question after an answer ("The failed jobs.", "Only
  PROD."): in the lab the model then answered for every application.
* A list continued past the results ("... up to `srv-amer-199`") that stays after the check is taken
  out of the answer (the lines before it stay) instead of marking the whole answer.
* A follow-up answered from the chat's own results (every number in them) is not sent back for a new
  query.
* A saved chart asked for the top N that shows more categories is told NOT DONE, with how to do it (in
  the lab the model listed the first 5 rows of the chart, sorted by name, as "the top 5").
* Names in `code` are checked like the others (`srv-amer-200`, a series continued, was missed in
  backticks); `n1-n5` of two given names is not flagged. A big result says how many rows have an empty
  value (201 "servers" were 200 and one row without a server).
* The numbers check no longer reads the date of "now" as a period (30 September was 43,200 minutes:
  a made-up 43 passed on the 30th of the month); the rest of a share the answer shows (99.00 %
  available next to 1.00 % of errors), a converted value rounded twice (19.1949 GiB written 19.20)
  and the unit constants (1,073,741,824 bytes per GiB) are not marked as made up, nor a number said
  as rounded ("roughly 12,300", to the hundred). The numbers check
  asks to delete the sentences it cannot support, rather than to keep them.
* "How many" answered with shares or rates only is sent back once for the count; a result cut by the
  SQL's own LIMIT says that more rows may match (in the lab "61 of the 100 failures" were 100 rows of
  358).
* A question of many parts (a manager's summary of five figures) gets half as many tool calls more;
  a tool call the model writes as text when its calls are used up is not shown as the answer (the
  results it had are); the instructions tell to compare periods one query per period.
* Charts the agent saves or changes get the query context Superset's front end would save (Superset's
  MCP service saves none, so their data API, CSV and text reports failed with "Chart has no query context
  saved"), mixed charts with their two queries; a chart made in Explore keeps its own; a chart type it
  cannot be written for keeps none.

## 0.5.0 (2026-09-29)

* **Context**: every night (after the day's learning) the agent writes the system's documentation,
  *Functional* and *Technical* (Data dictionary -> Context), from what the team shares (documents and
  sites, catalog, team memory, data dictionary, Helpful answers; not the raw chats). Facts pages are
  written without the LLM (each data source, each inventory of servers, services, applications,
  environments, regions, clusters and teams, the glossary, the rules and facts); summary pages (how
  the system works, the technical overview, one page per main application) by the LLM from the
  evidence only, citing it, marked AI-written, and only when their evidence changed (at most
  `context.max_llm_calls` calls per build). A page is shown only to the users who may query every
  database it draws from; admins correct pages (never written over); the agent finds them in its
  knowledge search, below the catalog and the documents. `superset supagent context --build`.
  Tables: `superset supagent init` adds `supagent_context` (schema 5).
* **Data dictionary**: a *Knowledge* tab (the catalog, the documents and sites, the team memory, read
  only) and, in the *Learned* tab, what the agent learned by itself (its catalog entries with their
  evidence, where the data of the questions was found, the relations measured, the AI descriptions
  to verify), each filtered by the databases the user may query. The long lists (query timings,
  changes, relations, and the runs of the settings page) come in pages, like Browse.
* `superset supagent prompt "question" --user U`: what the LLM is given for a question (the team's
  rules, the user's and the team's memory, where the data is with its descriptions, the knowledge
  found: documents, catalog, Context, learned answers), without asking the LLM. A test checks, end
  to end, that each of them reaches the LLM, and nothing the user may not see.
* **Nothing the team puts in is missed, nothing given twice**:
  * a description written in the Data dictionary, a catalog entry saved, deleted, restored or
    imported is used by the next answer on every server (a knowledge stamp in Superset's database
    makes each web server and worker read the dictionary, the catalog and what not to use again,
    instead of after 1 to 5 minutes), and the agent's search finds it at once (its pieces written
    and embedded straight away; before: at the next learning run). A description the catalog no
    longer gives is taken back (unless a person wrote another one since);
  * the team's words: the glossary terms of a question (their words, a code such as D-1 or W-4 that
    their definition uses, the terms they name) are given in full with the question, before where
    the data is; each term is also its own piece of the search (the whole glossary was one piece,
    rarely found);
  * the knowledge found with a question no longer repeats what the other parts give (a metric of
    the same name in two databases, the metrics of "Where the data is", the learned answers, the
    memories, the team's rules): its room goes to the catalog, the documents and the Context (a
    Context page counted as found much lower than it was; now at most two, the page about a subject
    of the question first);
  * the columns the OpenSearch connector computes (the business-day label and time of osagg) are in
    the dictionary with what they are, and the catalog's descriptions reach them;
  * saving a memory or a document no longer reads the whole dictionary again.
* `superset supagent check-knowledge`: is everything the team put in given to the agent? Pieces out
  of step, pieces without a vector, catalog entries ignored (invalid) or in conflict, names the
  catalog describes that the dictionary does not have (misspelled, or not learned: their text reaches
  nothing), rules not given in full, what waits for an admin. Exit code 1 when there is a problem.
* **Numbers checked**: every number of an answer must come from what the agent was given (a value
  of a query result, as shown or rounded, a share as a percentage, seconds in minutes, bytes in GB, a
  column's total or average, the total of its first rows, a row count, a rate within a row, a
  duration between two times; the question's, the chat's and the knowledge's numbers). Otherwise the
  agent is asked once to take it from a query (totals, rates, differences computed in the query),
  and a number still made up is marked in the answer. Replayed on the lab's 271 stored answers, it
  caught totals added up wrongly (7,014 or 6,461 failed jobs for 7,011). Setting
  `agent.check_numbers` (on).
* **The team's rules are applied**: in the lab the model ignored a catalog rule ("exclude UAT unless
  asked") in 4 answers out of 4, although it was in its instructions. The rules now also come next
  to the question (in full when short) and win over the learned answers; and a rule that filters on a
  field or label and asks for it (exclude, only, unless, never...: `ENVIRONMENT_TYPE = 'UAT'`) is
  checked on the queries: a query on data that has that field and does not use it sends the answer
  back once, then the answer is marked (unless the question asks for the rule's value); a rule that
  only says what a value means ("KO = failed") is never checked that way.
* **Names too**: a server, host or other name with digits that the answer writes must come from what
  the agent was given (in the lab it answered "srv-amer-000 through srv-amer-199" after seeing 25 of
  the servers: the series was continued, and wrong).
* **A value that does not exist** ("the jobs of ZEPHYR"): a count of 0 now comes with the
  dictionary's note that the value is not one of the field's values, so the answer says so instead of
  "0 jobs failed".
* **LLM usage page** (admins: the *LLM usage* tab next to *Settings*): every call to the LLM is recorded
  with what it was for (the answers in the chat, the daily learning, the Context, the memory, learned
  answers, the agent catalog, tidying, tests), for whom, its model, its context size (tokens sent), the
  tokens written, how much came from the LLM server's prompt cache, its time, and whether it failed. The
  page shows them for a period (the last 24 hours, 7, 30 or 90 days, or dates; by hour or by day, in
  the viewer's time zone): totals, tokens or calls over time by task, per person, per task, per model,
  the answers (time, LLM and tool calls per answer, answers sent back by the checks, answers marked),
  the biggest contexts and the slowest answers. Calls are kept `usage.keep_days` (90). Table
  `supagent_llm_call` (schema 7: `superset supagent init`).
* **Fixed**: a data source's Context page listed its links with the other data sources, naming their
  metrics to users who may not query them; the links are now pages of their own, seen only by the users
  who may query both databases.
* **What is happening now**: "what is happening in production / with an application / on this metric,
  chart or dashboard", "is everything normal" get a procedure and the tools for it: the dashboards and
  charts about the subject (Superset's charts and dashboards are now part of the knowledge: what each
  shows, its dataset, metrics, filters, the dashboards it is on; seen only by the users Superset lets
  open the chart, or the dashboard and all its charts), their latest data (`get_chart_data`), the team's
  checks and limits, the alerts
  firing, the comparison with the usual (the same window of the previous weeks), and a screenshot of
  a chart that shows a problem.
* **Follow-ups get the tools they need**: "what charts are in it?" after a question about a dashboard
  had no Superset tool (it named no chart nor dashboard); a question that refers back now gets the
  tools and instructions of the one it refers to. A saved chart must have a name saying what it shows
  and its period (Superset's automatic names repeated "Sum(x) by y" for two different charts).
* **More of Superset's MCP tools**: save a query in SQL Lab (`save_sql_query`), a link that opens SQL
  Lab with a query (`open_sql_lab_with_context`), a link to explore a dataset (`generate_explore_link`),
  the data of an existing chart (`get_chart_data`), offered when a question asks for them; an answer
  saying a query was saved in SQL Lab is checked like a chart or a dashboard. After a chart is saved or
  changed, the agent is told what the saved chart returns (rows, first values), so that its answer
  describes the chart, not the intent; a chart of a period on a table must filter that period.
* **Mimir tenants**: `__tenant_id__` usually separates applications or subjects: the agent filters on
  the tenant a question is about, groups by it to compare, never adds tenants up unless asked, and
  names them; "Where the data is" lists a metric's tenants, and the Context inventory has a Tenants
  section.
* **The Context stays short with a big dictionary** (10,000 metrics, 80,000 labels): a data source's
  page lists the 25 metrics and indices that matter (a person's description, the catalog, the ones the
  answers used and the learned answers), the rest counted by domain, not every description.
* **Results named, tries not shown**: an answer's results were shown as "Result 1", "Result 2"... with
  nothing to tell them apart. A query run again in the same shape (the same table, columns and time
  window: fixed after an error, a check or a rule) now replaces its earlier try (still listed in the
  answer's tool calls) when it only adds conditions; other conditions (PROD, then UAT) are a comparison
  and both stay. Each result is named by what it shows ("FAILED by APPLICATION · 23 Sep", "CPU busy %
  over time · 23 Sep 00:00-08:00"); two results of the same name say what differs (their filters).
* **A reply the LLM server cannot read** (a tool call of 53,000 characters, cut): the model is asked
  once again with short arguments instead of the answer failing with an HTTP 500; after that, it says
  what it did. An aggregate inside an aggregate on the metrics (`AVG(SUM(...))`) now comes with the way
  to write it (the ratio of the two sums is already the share over the window; the 5 busiest with
  ORDER BY ... LIMIT 5).
* **Dashboards of several charts**: the agent has twice the tool calls when it builds charts and
  dashboards, is told not to spend them re-checking the data, and when the calls run out it writes
  what it saved (with the links) and what remains, instead of "stopped after too many tool calls".
  A dataset on OpenSearch whose SQL has an ORDER BY could not be created (osagg turned the LIMIT 0
  Superset adds into a top-0 request that OpenSearch refuses): the dataset's SQL is wrapped.
* **AI descriptions**: a unit is written only when the name spells it or the values prove it (in the
  lab a duration in seconds, named `..._d`, was described "in days"); in "Where the data is" an
  unverified AI description is marked as such.
* **The agent asks when a question can mean two things** that give different numbers (two fields or
  metrics that fit, a term nobody defined): one short question naming the readings and the one it
  would take, instead of guessing; otherwise it says in one line which reading it took. The user's
  answer is learned (a team definition, for an admin to approve).
* **No copies in the team's knowledge, and a real Delete**: writing again a memory that exists gave a
  second one (removing a memory only disabled it, and the next one was a new copy); a catalog entry
  could be created twice. Now a memory written again is the same one (brought back if a person writes
  it after it was disabled; one learned again from a chat stays refused), Delete removes a memory for
  good (the user's own, or any for an admin, with *Delete* in the settings' Team memory list; *Disable*
  keeps one unused), `superset supagent init` merges the copies already there, and the catalog refuses
  a second entry of the same title, or of the same classification and content ("edit that one").
* **Not helpful, and why**: after Not helpful, the chat asks what was wrong (optional). The reason is
  shown to the admins (`superset supagent gaps`) and what it says about the data is proposed to the
  memory. Column `feedback_reason` (schema 6).
* **The chat panel on Superset's pages**: with a long conversation open, the buttons Conversations,
  New conversation and Memory scrolled out of sight (the panel's page grew with the conversation);
  now only the messages scroll.
* **Fixed (0.4.8)**: "not used" was also read inside an explanation ("mode idle = unused" in the
  description of a CPU metric made the agent refuse that metric). It now counts only when the
  description, or one of its sentences, starts by saying so.

## 0.4.8 (2026-09-29)

* **Learning much faster on metric names with dots**: the batched Mimir requests (series counts,
  depth of the history) escaped a dot in a way PromQL refuses ("unknown escape sequence"), and every
  batch with such a name fell back to one request per metric (the history: about 7 per metric).
* **No more paying twice for label descriptions**: labels found on newly profiled metrics take the
  description of the same name in the same database (a person's first) without an LLM call; the
  descriptions show the LLM calls and tokens apart from the copies.
* **Steps of a run**: every run lists what it did, step by step (per database: listed, new, due,
  profiled, requests, errors, batches read one at a time with their first error, history, changes
  by type; then descriptions, relations, catalog, categories, agent catalog, generic questions,
  search index, check), with times and durations, also for a run in progress and for the step a
  stopped run was doing; each step is also in the server log. "Objects learned or updated" (which
  counted every object seen again) is replaced by the new objects found.
* **The search index no longer embeds every metric again after each run**: its text had the series
  count and sampled label values, which change every run.
* **"Not used" is honoured**: a person's description saying a field, label, metric or index is not
  used keeps the agent from proposing it and from querying it (a query or chart that uses it is
  refused with the team's words).

## 0.4.7 (2026-09-29)

* **Questions about an earlier answer**: "create the chart in Superset of that finding" was
  answered from the question's own few words (the agent looked for other data, and saved a chart
  of something else). Now the agent is given, with the new question, what the last two answers
  were computed from: the queries that gave their rows (tool, database, SQL or PromQL, time window,
  columns; a query only written in an answer's text is marked as not run), and a question that
  refers back looks for the data of the question it refers to.
* **CPU usage** hints give the busy % (`100 * SUM(rate) FILTER (WHERE mode <> 'idle') / SUM(rate)`)
  for CPU-seconds metrics with a `mode` label: the sum of every mode is the number of cores, which
  an answer about "CPU usage" could show as a flat 4.00.
* **Charts of a calculated finding**: a percentage, a ratio or PromQL is saved as a Superset
  virtual dataset (`create_virtual_dataset`, only offered when a chart is asked; PromQL through
  promagg's `promql()`), then charted with the finding's time range. The tool checks the Dataset
  write permission (and database access for `promql()`), lets Superset check the SQL's tables, and
  gives back the same dataset when asked again. A chart field that does not exist now points to it.
* **Stop learning is immediate**: the run is marked stopped at once (also one whose process
  died), and *Learn now* starts a new one right away (before: "stopping" until its next step, which
  could be the end of a long LLM call, and a new run waited). The run also stops while it waits for
  the last descriptions or for the people's answers.

## 0.4.6 (2026-09-29)

* The same code as 0.4.5, published under a new version number (a package mirror that
  had kept 0.4.5 as not found fetches 0.4.6 as new). Everything below 0.4.5 applies.

## 0.4.5 (2026-09-29)

* **Celery workers without Redis, several web servers and workers**: the workers can use
  Superset's own database as their queue (`broker_url = "sqla+" + SQLALCHEMY_DATABASE_URI`, five
  lines in `superset_config.py`, see *Celery workers and beat*). Every worker writes a heartbeat
  in Superset's database (every 30 seconds, removed when it stops), so `agent.executor` = `auto`
  sees the workers with any broker (a queue in a database cannot carry Celery's ping), and the
  settings page counts them.
* **One question, one answer**: a question is answered by the first process that starts it (worker
  or web server), the others leave it; a busy worker leaves the next questions to the other
  workers. In `auto`, a question no worker started within 15 seconds is answered by the web server
  that received it; with no worker alive, the web server answers at once.
* `agent.queue_keep_days` (default 90): the delivered messages of a queue in Superset's database
  are deleted after that many days (Celery never deletes them), with the heartbeats of workers
  gone for a day, by the hourly tick.
* **Learning**: the databases never learned come first, each database gets a fair share of the
  time left (a database of thousands of metrics no longer keeps the others waiting for days), and
  the runs list shows, while the run goes, the database being learned, the ones still to come and
  the ones left out with the reason (before, only at the end of the run). One run at a time for
  all the hosts (a row lock while a run starts).
* A file made by an earlier answer (Excel, chart image) is found by the next answer on any worker
  or web server (it is kept in Superset's database), for the same user only.

## 0.4.4 (2026-09-29)

* **AI descriptions during the learning**: the LLM describes what has no description while the
  databases are read (the learner waits for the databases most of the time: the LLM works
  meanwhile), as the metrics and indices are learned, instead of after a database (0.4.3) or after
  the whole run (0.4.2). A Mimir of thousands of metrics that takes two hours to learn gets its
  descriptions during those two hours. Once every database is read: the relations between them
  all, the catalog, then the descriptions still missing with the time left.
* A run in progress shows in the runs list how many objects it learned or updated, and how many
  AI descriptions it wrote so far.

## 0.4.3 (2026-09-29)

* **Every database is learned, and a run says which ones it left out and why**: each run lists
  the osagg and promagg databases it did not learn, with the reason (not in `learn.databases`,
  or the learning user `learn.user` may not read it), and the names of `learn.databases` that
  match no database; so does `superset supagent learn --plan`. (A run learns every osagg and
  promagg database the learning user may read, unless `learn.databases` lists some.)
* **Descriptions during the learning, database by database**: each database is learned then
  described by the LLM (after the catalog), with a fair share of the time left, before the next
  database; the relations between them all are measured at the end, and the time left goes to
  the descriptions a database's share did not reach. The runs list shows each database's
  descriptions.
* **Stop learning**: a button on the settings page (and `superset supagent learn --stop`) stops the
  running run at its next step; it keeps what it learned and ends as "stopped", and *Learn now*
  starts a new one as soon as it stopped (a run whose process died does not block the next one
  for more than a minute and a half).

## 0.4.2 (2026-09-29)

* The chat panel's ⤢ button opens the full chat page again (in 0.4.1 it closed the panel: it was
  taken for a click on the Chat tab).

## 0.4.1 (2026-09-29)

* **The chat beside Superset's pages**: the Chat tab of the top bar no longer leaves the page: it
  opens the chat as a panel on the right, and the dashboard, chart, dataset or SQL Lab page stays
  usable beside it (it narrows to make room). A link to Superset in an answer (a chart, a
  dashboard) opens in the page while the chat stays open; other sites open in a new tab. The
  panel stays open from page to page in the browser tab, can be resized by dragging its left
  edge, and follows Superset's light or dark theme. Ctrl+click on the tab, or the panel's ⤢
  button, still opens the full chat page. Only for the users who may chat; never on embedded or
  standalone dashboards. Added through Superset's own place for custom page scripts
  (`tail_js_custom_extra.html`, kept as the deployment has it): nothing to configure.

## 0.4.0 (2026-09-29)

Faster answers, fewer wasted calls, learning runs that never block, and commands to measure it.
Nothing added to the pages or the chat; the same install (pip, `superset supagent init`, restart).

* **The instructions stay in the LLM server's prompt cache**: what is found for a question (where
  the data is, the knowledge, the learned answers, the user's memories) now comes with the
  question instead of inside the instructions, which (with the tools) are the same from one
  question and one user to the next. Measured on the lab LLM (llama.cpp): the first step of an
  answer processed 4,500-4,700 prompt tokens in 25-27 s; now 1,300-1,550 in 9-11 s (3,188 from
  the cache).
* **An empty result says why**, from the data dictionary (no extra query): a value in the wrong
  case ("'failed' is written 'FAILED'"), not a value of the field or label (the closest ones), a
  time window before the data starts or after it stopped.
* **No call twice**: an identical call that succeeded is not run again in the same answer
  (reading again after a save is allowed).
* **An empty LLM answer** is asked again twice; still empty after a query succeeded, the answer
  shows that result instead of failing.
* **An answer that announces a step without taking it** ("Let me run the query.") is sent back
  once; offers ("if you want, I can...") are not.
* **All-clear claims are checked**: an answer that says all is well while a check or a query it
  relies on could not run gets a one-line correction.
* **compare_to_usual**: is a metric unusual for this time? The same window on the previous weeks
  (median and median absolute deviation per series: normal, high, low; unknown with fewer than
  three weeks). Offered when a question asks ("unusual", "higher than usual", "anormal"...) and in
  investigations.
* **Where the data is, learned better**: associations no answer used for 60 days, or to a metric
  or index that is gone, are not used; one that sent the agent to data that was not there (an
  error, no rows, while the answer came from elsewhere) loses a use. Learned answers and memories
  naming a metric or index that no longer exists are not given to the agent.
* **Better matching**: failed / failure / failing, alerting / alerts, throttled / throttling meet
  (stems of at least four letters; `init` stems the stored words again); a match on a rare word
  (elasticsearch) counts more than one on a word hundreds of names have (node).
* **Knowledge search**: a piece found by meaning only must be close enough (cosine 0.35, within
  0.2 of the closest); each result of `search_knowledge` says which search found it.
* **Learning runs never block at the end**: `learn.llm_per_run` is gone. The LLM describes what
  has no description 100 objects at a time (10 per request, each request saved at once), metrics
  and indices first, until the run's time limit; the next run goes on. A label is described once
  per database for every metric that has it (not once per metric). The relations are measured
  reading the objects in steps (never tens of thousands of labels at once) and written 100 at a
  time; a relation marked Wrong holds for the label name of every metric (the first run of 0.4.0
  may measure some relations again: the label that stands for a name is now always the same);
  the rewriting of older learned answers stops at the time limit too.
* **People first**: the background LLM work (the daily learning, learned answers and memory from a
  Helpful) waits while answers are being computed (2 minutes at most per call).
* **Measure it**: `superset supagent stats` (where the time of the answers goes, prompt sizes,
  prompt cache share, slowest answers), `superset supagent evaluate` (does "Where the data is"
  find the data of the Helpful answers: hit@1, hit@3, MRR; also after each learning run),
  `superset supagent gaps` (questions not answered well, learned answers about data that is
  gone), `superset supagent test-llm --profile` (thinking, tool calls, prompt cache).
* `chats.keep_days` (0, the default: keep): chats nobody used for that long go; what they taught
  stays.
* Run `superset supagent init` (one new table; the stored words are stemmed again).

## 0.3.0 (2026-09-28)

Faster, surer answers: the agent is told where the data is, gets short strict instructions and
only the tools the question needs, and learns where the data was from its own answers.

* **Where the data is, before the LLM starts**: the metrics, indices and fields whose names
  (split on `_ : . -`), HELP texts, descriptions and synonyms match the words of the question,
  with built-in synonyms (cpu / processor, mem / memory, es / elasticsearch, disk / fs, French
  words...), are given to the agent with their database id, type, unit, labels and a SQL to
  adapt. It uses the live list of metric names, so it works while the dictionary is empty or
  still learning (10,000 names: well under a second), and only the databases the agent may use
  and the user may query.
* **Learning where the data is from the answers** (`learn.associations`, on by default): the
  words of a question and the metrics or indices its successful queries read; the next
  questions with those words find them first. *Not helpful* takes them back. These are not
  learned answers (that list still only holds what users marked *Helpful*); switch it off with
  `learn.associations = false`.
* **Short, strict instructions**: the rules every answer needs (about 40% shorter), then only
  the sections the question asks for (saving charts, investigations, files / e-mails / reports,
  images); in the chat, the tools that save charts, make files, e-mails, reports or images are
  offered only when the question asks for them. One query when possible; a failing call is
  fixed once, never repeated, and after two failures the agent answers with what it has.
* **The chat draws the charts**: to "see a chart", the agent runs the query (the page shows it
  as a table and a chart); `chart_from_sql` (images) is not offered without Chromium on the
  host, nor `chart_image` without a webdriver.
* **Databases**: every tool takes a database id or name (in any case, or with a letter wrong);
  a SQL on a metric or on `all_metrics` goes to the metrics database; the agent uses only the
  OpenSearch (osagg) and Prometheus / Mimir (promagg) databases unless `agent.databases`
  lists others.
* **Statements are knowledge**: a message that tells something ("STATUS_INFO = KO means the job
  failed", "this metric is the CPU of the cluster nodes") is read for durable facts and rules
  (team ones wait for an admin's approval, `memory.team_approval`).
* **Memories within a budget** (`memory.prompt_chars`, 2,000 characters): the memories given with
  every question are the rules, then the preferences, then the facts; the facts left out are
  still found by the knowledge search when a question is about them. Statements are learned
  now, so the block no longer grows with them.
* **Extracts hold every row**: an Excel extract gets no LIMIT unless the user asks for the first
  N, and when the SQL's own LIMIT is reached the tool says so (the agent runs it again without
  it). Before, an extract could stop at the LIMIT of the tool's example while the answer said
  "all the rows".
* A table name that is no index or metric (in a JOIN too) is named in the error, with the
  closest names, instead of "JOIN not supported" or "Did you mean pg_prepared_statements".
* The knowledge search is updated during a learning run (every 500 metrics, and after each
  database), not only at its end. `describe_data` no longer shows unknown time ranges.
* Run `superset supagent init` (one new table).

## 0.2.5 (2026-09-28)

* **Learning again from scratch**: `superset supagent forget-learned` shows, per database, what
  the learning learned (nothing changes without `--yes`); `--yes` forgets it (dictionary
  objects with their statistics and AI-written descriptions, measured relations, history of
  changes) for every database or those given with `--database`, and the next run learns them
  again as new. The catalog entries, learned answers, query timings, memory, documents, chats
  and settings are kept, and so is what admins did in the Data dictionary page (descriptions
  written or approved there, synonyms, relations marked Wrong); `--everything` forgets that too.

## 0.2.4 (2026-09-28)

* **The pages load their new files after an upgrade**: Superset lets browsers keep static files
  for a year, and supagent's URLs did not change with its files, so a browser could keep the
  former CSS with the new theme script: a half-dark page (dark bubbles with dark text on a light
  page), and former JavaScript fixes missing. Every CSS and JavaScript URL now has its content
  hash. (One Ctrl+F5 is enough for browsers that already hold the former files.)
* **Thousands of metrics are learned in a few runs**: the series counts of 50 metrics come from
  one query, the labels of metrics with a few series from one shared request, and each metric
  has one statistics query of its own: about one request per metric instead of about ten for a
  new one. The start of the data (the depth of the history) is looked up afterwards with the time
  left, about 8 label-index requests per 50 metrics instead of about 7 per metric. Checked on the
  lab Mimir: the same series counts and label values as before for all 28 metrics; 3,000
  metrics in the tests: 60 count queries, 3,000 statistics queries, 60 label requests, 60
  history requests. `learn --plan` gives the new estimate and the history lookups apart.
* **The settings page says why a run is partial**: "N of M due today profiled; stopped at the
  time limit (learn.max_minutes): the next run continues"; history lookups left for later do not
  make a run partial.
* **Wrong relations**: an admin marks a measured relation **Wrong** in *Data dictionary →
  Relations*: it is never measured again nor given to the agent (**Restore** undoes it). A
  catalog entry of classification *relationships* states the right one. Run
  `superset supagent init` (two new columns).

## 0.2.3 (2026-09-28)

* A chat whose first message is not a data question (a greeting) is now named too; before, it
  stopped `superset supagent tidy-learned` (and the daily renaming) from naming the other chats.

## 0.2.2 (2026-09-28)

* **Stop works at once, and no chat is blocked**: Stop marks the answer stopped immediately and
  the chat takes the next question right away (it answered "the previous question is still
  being answered" until the step in progress ended). The run that was in the middle of an LLM
  call or a query never writes over the stopped answer and learns nothing from it. The chat
  page kept checking a stopped answer after another chat was opened, which turned *Send* into
  *Stop* in every chat: fixed.
* **Many users at once**: a running answer held one connection of Superset's database pool for
  its whole duration (idle in a transaction while it waited for the LLM); with many answers at
  once the pool ran out and every page hung. It now holds none while it waits. There is no
  one-at-a-time limit in supagent: see *Operations* in the README for what sets the number of
  answers in parallel (the LLM server, Celery's concurrency, the web server's workers).
* **Learned answers come only from Helpful**: an answer is no longer learned by itself. *Helpful*
  learns it (in the background: the LLM writes its generic question) as *helpful, to review*;
  an admin confirms or rejects it; *Not helpful* or taking *Helpful* back withdraws it unless
  an admin confirmed it. Upgrade (`superset supagent init`): the 0.2.x learned answers users
  had marked Helpful wait for review, the ones an admin had confirmed stay confirmed (told apart
  by their Helpful clicks: an admin-confirmed one that users had also marked Helpful goes to
  review too); the ones saved by themselves are kept but no longer listed nor used, and
  `superset supagent remove-auto-learned` deletes them.
* **Learned answers and chats are named by a short generic question** that the agent writes:
  standalone even when the message only continued or corrected an earlier one, without the
  ids, dates or names of one case ("Number of failed jobs for a given application on a given
  day"), in the user's language. Ids, numbers and dates never stay (checked, sent back once,
  then replaced); names are sent back once. The agent also says whether a question already
  learned asks the same thing: the answer then joins it instead of making a duplicate. The
  first answer of a chat gives it a 2-6 word generic name. `superset supagent tidy-learned`
  rewrites older learned answers and chat names and merges duplicates (the daily learning
  does it too).
* **The agent knows the limits of osagg and promagg** (they are not full SQL engines): what each
  can run is in its instructions and next to each database it lists; refusals come with how to
  rewrite the query (in steps, or pairs of values as `(A = x AND B = y) OR ...`). A query osagg
  cannot push down may read at most `agent.osagg_max_scan_rows` raw documents (20,000; the
  connection's own cap if lower): osagg counts first and refuses at once instead of reading
  hundreds of thousands of documents for minutes. On the lab, a question that took two refused
  queries now takes none.
* **Query timings show the whole query** (values replaced by `?`) with its last error; admins
  also see the last one as it ran.
* **The pages follow Superset's theme**: the mode chosen in Superset (light, dark or system),
  always light when Superset has no dark theme (`THEME_DARK = None`), and Superset's primary
  color. They followed the operating system only.

## 0.2.1 (2026-09-28)

* Metadata databases that are not UTF-8 (PostgreSQL created with LATIN1, MySQL without
  `?charset=utf8mb4`): answers and learning runs failed with "'latin-1' codec can't encode
  character '\u2013'" as soon as a text held a character the database cannot store (LLMs
  write – — ‑ ’ “ ” … all the time). supagent now finds the encoding of the connection once
  and folds what it writes: – → -, ’ → ', … → ..., blocks → #, letters outside the encoding
  lose their accent, the rest becomes ?; accents the encoding has (é, à, ç) are kept. Nothing
  changes on a UTF-8 database. Names the agent saves in Superset (charts, dashboards, reports)
  are folded the same way, and downloads keep any file name.

## 0.2.0 (2026-09-28)

Built for millions of index rows and billions of metric samples, and for learning from the team.

* **Gentle daily learning**: one run per day (`learn.hour`, `learn.days`), a cheap daily pass
  (metadata and mappings), statistics refreshed on a rolling basis (`learn.profile_every_days`),
  about 3 requests per metric, dated and rolled-over indices learned as one family, batched
  field statistics, a rate limit per database, timeouts, and a stop after repeated overload
  errors. `superset supagent learn --plan` estimates a run without reading data.
* **Catalog in separate entries**: title, classification, category and content, each with its
  history (restore, soft delete), checked before saving (YAML errors with line and column),
  protected against concurrent edits; import (merge or replace) and export. A person's entry
  always wins over one the agent wrote. The 0.1 catalog is split once, kept as a backup.
* **The agent writes catalog entries when the evidence is certain** (`learn.agent_catalog`):
  formulas of answers confirmed as helpful, team rules and facts approved by an admin,
  definitions quoted word for word from the documents. Marked *agent* with their evidence;
  taken back when the evidence breaks; never changed again once a person edits them, never
  written again once a person deletes them. `superset supagent agent-catalog`.
* **Learning from the answers**: the final query of each answer kept as a recipe (confirmed by
  *Helpful*, rejected by *Not helpful*) for similar questions of the team; query timings per
  kind of query; big results summarised for the LLM (the user still gets every row); raw reads
  of metrics with more than 50,000 series refused with advice.
* **Answers from the tools only**: an answer with no tool call, or showing results no query
  returned, goes back to the model once (and is marked if it still does); `SUM` / `AVG` of a
  counter's raw value is refused with the right way (`rate`, `increase`, the catalog's
  formulas); query results reach the model with their column sums, and it must quote them
  rather than add numbers up; `check_health` says when its entities match nothing instead of
  "no breach"; `send_email` does not attach the same extract twice.
* A learning run stopped by a restart is marked *interrupted* and the day's run is tried again
  (3 times a day at most); a metric whose data stopped costs 2 lookups instead of a bisection.
* **Memory**: preferences of a user and rules and facts of the team, learned from explicit
  signals ("always", "from now on", "remember", "toujours", "désormais"...) and *Helpful*
  answers; team memories wait for an admin's approval (`memory.team_approval`). *Memory* drawer
  in the chat, team memory on the settings page.
* **Knowledge search**: words (PostgreSQL full-text search) and meaning (an OpenAI-compatible
  embedding model such as BGE-M3; vectors as float16 in Superset's database, or Qdrant), fused;
  only what the user may see is searched. No database extension (no pgvector).
* **Documents and sites**: uploaded text, Markdown and HTML, web pages and sites fetched again
  every N days, with allowed domains and size limits.
* Data dictionary: a search tab and the learned answers with their timings.
* New dependency: none (numpy and requests come with Superset).

## 0.1.0 (2026-09-27)

First version: the agent inside Superset.

* Chat page: the **Chat** tab of Superset's top bar (the dictionary and the settings are in
  Superset's Settings menu). Answers come from Superset's Celery workers, or from a thread
  of the web server when no worker runs, with the permissions of the user who asks. Tools
  run in-process: SQL, the learned dictionary, Excel extracts, screenshots of charts and
  dashboards, e-mails, scheduled reports, PromQL, health checks, alerts, and Superset's MCP
  tools for charts and dashboards, behind a check that the MCP service acts as the user who
  asks.
* Result views: the rows of every query as a table (sortable) and a chart (lines over time,
  horizontal bars for rankings, figures for one row), with copy, CSV, Excel and PNG. Files
  are kept in Superset's database. Copy buttons on questions, answers, SQL and code blocks.
  Stop button. *Helpful* keeps the SQL as an example for similar questions.
* The data dictionary learned every day. For indices and fields (osagg): type, fill rate,
  values, ranges, time range. For metrics and labels (promagg): type, unit, HELP text,
  series, data range, rates, percentiles, label values. It also keeps the measured relations
  with their evidence, metric families, the catalog (curated, verified), LLM descriptions
  (marked unverified) and the changes from run to run.
* Admin settings: LLM authentication `none`, `token` or `middleware` (OAuth2 client
  credentials with consumer key and secret, a client certificate, and a token renewed before
  it expires). Learning schedule and scope, catalog import, learning runs, test button.
* `superset supagent` commands, and the MCP server mode for other agents.
* Chat details: every question and answer shows its date and time (and a running answer the
  time spent); a tool list opened during an answer stays open.
