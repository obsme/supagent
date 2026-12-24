"""supagent's tables, in Superset's own database (PostgreSQL, MySQL or SQLite).

They are created and upgraded by `superset supagent init` (their own schema version in
supagent_meta), outside Superset's Alembic history, and hold no foreign key to Superset's
tables (ab_user, dbs): deleting a user or a database connection is never blocked; rows that
refer to a missing one are ignored.
"""

from __future__ import annotations

import datetime as dt

import sqlalchemy as sa
from superset import db
from superset.extensions import encrypted_field_factory

from supagent.textsafe import SafeString, SafeText

SCHEMA_VERSION = 24


def _now() -> dt.datetime:
    return dt.datetime.utcnow()


class Meta(db.Model):  # type: ignore[name-defined]
    __tablename__ = "supagent_meta"
    key = sa.Column(SafeString(64), primary_key=True)
    value = sa.Column(SafeText)


class Setting(db.Model):  # type: ignore[name-defined]
    """Settings changed in the admin page or with `superset supagent settings`. Secrets (tokens,
    consumer secrets) are encrypted with Superset's key (SECRET_KEY)."""

    __tablename__ = "supagent_setting"
    key = sa.Column(SafeString(128), primary_key=True)
    value = sa.Column(sa.JSON)
    secret = sa.Column(encrypted_field_factory.create(sa.Text))   # encrypted with Superset's SECRET_KEY
    updated_at = sa.Column(sa.DateTime, default=_now, onupdate=_now)
    updated_by = sa.Column(SafeString(255))


class Source(db.Model):  # type: ignore[name-defined]
    """A Superset database the learner reads: metrics (promagg) or indices (osagg)."""

    __tablename__ = "supagent_source"
    id = sa.Column(sa.Integer, primary_key=True)
    database_id = sa.Column(sa.Integer, nullable=False, unique=True)
    database_name = sa.Column(SafeString(255))
    backend = sa.Column(SafeString(32))        # promagg | osagg
    last_learned_at = sa.Column(sa.DateTime)
    stats = sa.Column(sa.JSON)


class KObject(db.Model):  # type: ignore[name-defined]
    """One thing the agent knows: an index, a field, a metric, a metric label, a metric family."""

    __tablename__ = "supagent_object"
    __table_args__ = (sa.UniqueConstraint("source_id", "kind", "parent", "name", name="uq_supagent_object"),)
    id = sa.Column(sa.Integer, primary_key=True)
    source_id = sa.Column(sa.Integer, sa.ForeignKey("supagent_source.id", ondelete="CASCADE"), index=True)
    kind = sa.Column(SafeString(16), nullable=False)          # index | field | metric | label | family
    parent = sa.Column(SafeString(512), nullable=False, default="")   # index of a field, metric of a label
    name = sa.Column(SafeString(512), nullable=False)
    data_type = sa.Column(SafeString(64))       # field: keyword, long, date...; label: string
    metric_type = sa.Column(SafeString(32))     # counter, gauge, histogram, summary, info, unknown
    unit = sa.Column(SafeString(64))
    backend_help = sa.Column(SafeText)          # HELP text of the exporter, mapping meta
    description = sa.Column(SafeText)
    description_source = sa.Column(SafeString(16))   # curated | backend | llm | inferred
    verified = sa.Column(sa.Boolean, default=False)  # a person wrote or approved the description
    category = sa.Column(SafeString(64))
    synonyms = sa.Column(sa.JSON)
    stats = sa.Column(sa.JSON)                 # cardinality, top values, value range, series, time range...
    first_seen = sa.Column(sa.DateTime, default=_now)
    last_seen = sa.Column(sa.DateTime, default=_now)
    gone_at = sa.Column(sa.DateTime)           # not seen by the last run
    updated_at = sa.Column(sa.DateTime, default=_now, onupdate=_now)
    fingerprint = sa.Column(SafeString(64))     # of the learned facts: unchanged objects are skipped


class Relation(db.Model):  # type: ignore[name-defined]
    """How two objects relate, with the evidence: e.g. metric label node <-> index field NODE,
    82 of 90 values in common."""

    __tablename__ = "supagent_relation"
    __table_args__ = (sa.UniqueConstraint("a_id", "b_id", "relation", name="uq_supagent_relation"),)
    id = sa.Column(sa.Integer, primary_key=True)
    a_id = sa.Column(sa.Integer, sa.ForeignKey("supagent_object.id", ondelete="CASCADE"), index=True)
    b_id = sa.Column(sa.Integer, sa.ForeignKey("supagent_object.id", ondelete="CASCADE"), index=True)
    relation = sa.Column(SafeString(32))        # same_values | shares_label | histogram_parts | curated
    evidence = sa.Column(sa.JSON)              # {"a_values": n, "b_values": m, "common": k, "coverage": ...}
    confidence = sa.Column(sa.Float)
    origin = sa.Column(SafeString(16))          # learned | curated
    rejected_at = sa.Column(sa.DateTime)        # an admin marked it wrong: kept so that it is never measured again
    rejected_by = sa.Column(SafeString(255))
    updated_at = sa.Column(sa.DateTime, default=_now, onupdate=_now)


class Run(db.Model):  # type: ignore[name-defined]
    __tablename__ = "supagent_run"
    id = sa.Column(sa.Integer, primary_key=True)
    kind = sa.Column(SafeString(16), default="learn")
    reason = sa.Column(SafeString(64))          # schedule | manual | cli
    started_at = sa.Column(sa.DateTime, default=_now)
    finished_at = sa.Column(sa.DateTime)
    status = sa.Column(SafeString(16), default="running")     # running | done | partial | error
    stats = sa.Column(sa.JSON)
    error = sa.Column(SafeText)


class Change(db.Model):  # type: ignore[name-defined]
    """What a learning run found different from the day before."""

    __tablename__ = "supagent_change"
    id = sa.Column(sa.Integer, primary_key=True)
    run_id = sa.Column(sa.Integer, sa.ForeignKey("supagent_run.id", ondelete="CASCADE"), index=True)
    object_id = sa.Column(sa.Integer, sa.ForeignKey("supagent_object.id", ondelete="CASCADE"), index=True)
    change = sa.Column(SafeString(32))          # new | gone | back | type | unit | cardinality | range
    detail = sa.Column(sa.JSON)
    at = sa.Column(sa.DateTime, default=_now)


class Conversation(db.Model):  # type: ignore[name-defined]
    __tablename__ = "supagent_conversation"
    id = sa.Column(sa.Integer, primary_key=True)
    user_id = sa.Column(sa.Integer, index=True, nullable=False)   # ab_user.id, no foreign key
    title = sa.Column(SafeString(255))
    created_at = sa.Column(sa.DateTime, default=_now)
    updated_at = sa.Column(sa.DateTime, default=_now, onupdate=_now)


class Message(db.Model):  # type: ignore[name-defined]
    __tablename__ = "supagent_message"
    id = sa.Column(sa.Integer, primary_key=True)
    conversation_id = sa.Column(sa.Integer, sa.ForeignKey("supagent_conversation.id", ondelete="CASCADE"),
                                index=True)
    role = sa.Column(SafeString(16))            # user | assistant
    content = sa.Column(SafeText)               # question, or the answer (Markdown)
    status = sa.Column(SafeString(16), default="done")   # pending | running | done | error | cancelling | cancelled
    steps = sa.Column(sa.JSON)                 # tools called so far: name, arguments, seconds, result head
    files = sa.Column(sa.JSON)                 # files the answer made (images, Excel), by id
    results = sa.Column(sa.JSON)               # rows of the queries it ran (table / chart views of the page)
    feedback = sa.Column(sa.Integer)           # +1 / -1
    feedback_reason = sa.Column(SafeText)      # what was wrong, said with Not helpful (for the admins, the memory)
    task_id = sa.Column(SafeString(64))
    created_at = sa.Column(sa.DateTime, default=_now)
    updated_at = sa.Column(sa.DateTime, default=_now, onupdate=_now)   # last progress (steps saved)
    finished_at = sa.Column(sa.DateTime)
    # 14: the subject of the chat a question and its answer belong to (1, 2, ...): the answer is given the messages
    # of its subject only (supagent.knowledge.topics); empty for the messages of older versions
    topic = sa.Column(sa.Integer)


class File(db.Model):  # type: ignore[name-defined]
    """A file an answer made (chart image, Excel extract), kept in the database so that the web
    server can serve what a Celery worker on another host wrote; removed after
    tools.keep_days."""

    __tablename__ = "supagent_file"
    id = sa.Column(sa.Integer, primary_key=True)
    message_id = sa.Column(sa.Integer, sa.ForeignKey("supagent_message.id", ondelete="CASCADE"), index=True)
    name = sa.Column(SafeString(255))
    mime = sa.Column(SafeString(128))
    size = sa.Column(sa.Integer)
    data = sa.Column(sa.LargeBinary)
    created_at = sa.Column(sa.DateTime, default=_now)


class Example(db.Model):  # type: ignore[name-defined]
    """Questions answered well (thumbs up), kept with the SQL that answered them: the agent
    sees the closest ones as examples."""

    __tablename__ = "supagent_example"
    id = sa.Column(sa.Integer, primary_key=True)
    question = sa.Column(SafeText)
    sql = sa.Column(SafeText)
    database_id = sa.Column(sa.Integer)
    tools = sa.Column(sa.JSON)
    message_id = sa.Column(sa.Integer)
    created_at = sa.Column(sa.DateTime, default=_now)


class Entry(db.Model):  # type: ignore[name-defined]
    """One piece of the catalog, edited on its own: a glossary, one index, a group of metrics,
    relationships, health checks, rules for the agent, notes. Deleting is soft; every change is
    kept in supagent_entry_version."""

    __tablename__ = "supagent_entry"
    id = sa.Column(sa.Integer, primary_key=True)
    title = sa.Column(SafeString(255), nullable=False)
    classification = sa.Column(SafeString(32), nullable=False)    # glossary | index | metrics | relationships |
    #                                                              checks | rule | note
    category = sa.Column(SafeString(128))
    fmt = sa.Column(SafeString(16), default="yaml")               # yaml | text | markdown
    content = sa.Column(SafeText)
    enabled = sa.Column(sa.Boolean, default=True)
    version = sa.Column(sa.Integer, default=1)
    deleted_at = sa.Column(sa.DateTime)
    created_at = sa.Column(sa.DateTime, default=_now)
    created_by = sa.Column(SafeString(255))
    updated_at = sa.Column(sa.DateTime, default=_now, onupdate=_now)
    updated_by = sa.Column(SafeString(255))
    origin = sa.Column(SafeString(255))        # written by the agent: what it came from (formula:..., memory:<id>,
    #                                           doc:<id>); the agent changes it only while it made the last change
    evidence = sa.Column(sa.JSON)             # the agent's evidence (answers, approval, quoted document)


class EntryVersion(db.Model):  # type: ignore[name-defined]
    __tablename__ = "supagent_entry_version"
    id = sa.Column(sa.Integer, primary_key=True)
    entry_id = sa.Column(sa.Integer, sa.ForeignKey("supagent_entry.id", ondelete="CASCADE"), index=True)
    version = sa.Column(sa.Integer)
    title = sa.Column(SafeString(255))
    classification = sa.Column(SafeString(32))
    category = sa.Column(SafeString(128))
    fmt = sa.Column(SafeString(16))
    content = sa.Column(SafeText)
    enabled = sa.Column(sa.Boolean)
    deleted = sa.Column(sa.Boolean, default=False)
    changed_at = sa.Column(sa.DateTime, default=_now)
    changed_by = sa.Column(SafeString(255))


class Recipe(db.Model):  # type: ignore[name-defined]
    """The shortest successful way an answer was reached: the final query (SQL, PromQL) or the
    chart configuration, with its time and size. auto after an answer, confirmed by Helpful,
    rejected by Not helpful; similar questions of the team start from it."""

    __tablename__ = "supagent_recipe"
    id = sa.Column(sa.Integer, primary_key=True)
    question = sa.Column(SafeText)
    words = sa.Column(SafeText)                  # the question's words, for matching
    tool = sa.Column(SafeString(64))             # execute_sql | promql_query | generate_chart | export_excel
    database_id = sa.Column(sa.Integer, index=True)
    target = sa.Column(SafeString(512))          # table / metric / index
    query = sa.Column(SafeText)
    signature = sa.Column(SafeString(64), index=True)
    args = sa.Column(sa.JSON)
    seconds = sa.Column(sa.Float)
    rows = sa.Column(sa.Integer)
    steps = sa.Column(sa.Integer)               # tool calls the answer needed
    # helpful: a user marked an answer Helpful (an admin confirms or rejects it) | confirmed |
    # rejected | auto: saved by itself by 0.2.1 and before (no longer listed nor used)
    status = sa.Column(SafeString(16), default="helpful")
    confirmations = sa.Column(sa.JSON)          # ids of the answers marked Helpful that it comes from
    generic = sa.Column(sa.Boolean, default=False)   # question written generic by the LLM (not the user's words)
    uses = sa.Column(sa.Integer, default=1)
    user_id = sa.Column(sa.Integer)
    message_id = sa.Column(sa.Integer, index=True)
    created_at = sa.Column(sa.DateTime, default=_now)
    last_used_at = sa.Column(sa.DateTime, default=_now)
    edited_by = sa.Column(SafeString(255))       # 14: an admin changed its question or its query
    edited_at = sa.Column(sa.DateTime)
    previous = sa.Column(sa.JSON)                # 14: its question and query before the last change
    # 0.9.6: what to keep of it, written by the agent from the whole discussion (knowledge.helpful), or by a person
    title = sa.Column(SafeString(120))
    description = sa.Column(SafeText)
    how = sa.Column(sa.JSON)                     # the steps, in order, each once
    tasks = sa.Column(sa.JSON)                   # the checks to do each time
    summary_by = sa.Column(SafeString(255))      # agent | the person who wrote it
    summary_at = sa.Column(sa.DateTime)


class Association(db.Model):  # type: ignore[name-defined]
    """A word of the questions and the table (metric or index) that successful answers to them
    read: how the agent learns where the data is from its own answers (learn.associations)."""

    __tablename__ = "supagent_association"
    __table_args__ = (sa.UniqueConstraint("word", "database_id", "kind", "parent", "name", name="uq_supagent_association"),)
    id = sa.Column(sa.Integer, primary_key=True)
    word = sa.Column(SafeString(64), nullable=False, index=True)
    database_id = sa.Column(sa.Integer, nullable=False)
    kind = sa.Column(SafeString(16), nullable=False)       # metric | index
    parent = sa.Column(SafeString(512), nullable=False, default="")
    name = sa.Column(SafeString(512), nullable=False)
    uses = sa.Column(sa.Integer, default=1)
    messages = sa.Column(sa.JSON)                          # the answers it comes from (the last 50)
    updated_at = sa.Column(sa.DateTime, default=_now, onupdate=_now)
    source = sa.Column(SafeString(16))                     # 14: empty (learned from the answers) | admin (by hand)
    added_by = sa.Column(SafeString(255))                  # 14: the admin who added it


class QueryStat(db.Model):  # type: ignore[name-defined]
    """How long each kind of query takes (literals removed), per database and table / metric."""

    __tablename__ = "supagent_query_stat"
    __table_args__ = (sa.UniqueConstraint("database_id", "signature", name="uq_supagent_query_stat"),)
    id = sa.Column(sa.Integer, primary_key=True)
    database_id = sa.Column(sa.Integer, index=True)
    target = sa.Column(SafeString(512), index=True)
    signature = sa.Column(SafeString(64))
    pattern = sa.Column(SafeText)                # the query with its literals replaced by ?
    calls = sa.Column(sa.Integer, default=0)
    errors = sa.Column(sa.Integer, default=0)
    total_seconds = sa.Column(sa.Float, default=0.0)
    max_seconds = sa.Column(sa.Float, default=0.0)
    total_rows = sa.Column(sa.Integer, default=0)
    last_error = sa.Column(SafeText)
    last_query = sa.Column(SafeText)             # the last query of this kind as it ran (admins see it)
    last_at = sa.Column(sa.DateTime, default=_now)


class Memory(db.Model):  # type: ignore[name-defined]
    """A preference, rule or fact learned from the chats (or written by a user): personal (only
    in its author's answers) or for the team (active at once or after an admin's approval,
    setting memory.team_approval)."""

    __tablename__ = "supagent_memory"
    id = sa.Column(sa.Integer, primary_key=True)
    scope = sa.Column(SafeString(8), default="user")          # user | team | group (0.9.6)
    user_id = sa.Column(sa.Integer, index=True)               # the author
    group_id = sa.Column(sa.Integer, index=True)              # scope group: the Superset group (a team)
    kind = sa.Column(SafeString(16), default="preference")     # preference | rule | fact
    text = sa.Column(SafeText, nullable=False)
    category = sa.Column(SafeString(128))
    status = sa.Column(SafeString(16), default="active")       # active | proposed | disabled | catalog (moved
    #                                                           into a catalog entry by the agent)
    source = sa.Column(SafeString(16), default="chat")         # chat | manual
    message_id = sa.Column(sa.Integer)
    created_at = sa.Column(sa.DateTime, default=_now)
    updated_at = sa.Column(sa.DateTime, default=_now, onupdate=_now)
    approved_by = sa.Column(SafeString(255))


class Note(db.Model):  # type: ignore[name-defined]
    """A note any user writes in a few seconds (what was said in a meeting, a decision, a fact the team must
    not lose): for the team (every user of the agent reads it) or for its author only. The agent finds it
    like the documents, and says whose note it is and when: a note is not verified (never a team rule, never
    a source of a query's condition); an admin may make a catalog entry of it."""

    __tablename__ = "supagent_note"
    id = sa.Column(sa.Integer, primary_key=True)
    scope = sa.Column(SafeString(8), default="team", index=True)     # team | user | group (0.9.6)
    user_id = sa.Column(sa.Integer, index=True)                       # the author
    group_id = sa.Column(sa.Integer, index=True)                      # scope group: the Superset group (a team)
    title = sa.Column(SafeString(300))
    text = sa.Column(SafeText, nullable=False)
    tags = sa.Column(sa.JSON)                                         # ["pricing", "meeting"]
    meeting_on = sa.Column(sa.Date)                                   # the day it is about (a meeting's), if said
    pinned = sa.Column(sa.Boolean, default=False)
    source = sa.Column(SafeString(16), default="page")                # page | command (/note) | dictionary | agent
    entry_id = sa.Column(sa.Integer)                                  # the catalog entry an admin made of it
    versions = sa.Column(sa.JSON)                                     # its states before the last changes (12)
    created_at = sa.Column(sa.DateTime, default=_now, index=True)
    updated_at = sa.Column(sa.DateTime, default=_now, onupdate=_now)
    updated_by = sa.Column(SafeString(255))                           # who changed it last (its author, an admin)


class ChartScan(db.Model):  # type: ignore[name-defined]
    """What the nightly look at a Superset chart found (0.7): its last full day against the same weekday of the
    weeks before, per series (high, low, data stopped), what it shows in words (the LLM's, cached on what it
    reads), and why a chart was left out. Read by the agent (chart_anomalies) for the users who may see the
    chart; one row per chart, replaced at each look."""

    __tablename__ = "supagent_chart_scan"
    id = sa.Column(sa.Integer, primary_key=True)
    chart_id = sa.Column(sa.Integer, nullable=False, unique=True)
    dashboard_ids = sa.Column(sa.JSON)                 # the dashboards it is on
    datasource_id = sa.Column(sa.Integer, index=True)  # its dataset (the permission filter)
    database_id = sa.Column(sa.Integer, index=True)
    scanned_at = sa.Column(sa.DateTime)
    day = sa.Column(sa.Date)                           # the day compared (the last full day before "now")
    status = sa.Column(SafeString(16))                 # ok | stale | skipped | error
    reason = sa.Column(SafeText)                       # why skipped, the error, or how it was read
    findings = sa.Column(sa.JSON)                      # [{metric, series, now, median, change_pct, deviations, verdict}]
    checked = sa.Column(sa.Integer)                    # series compared
    understanding = sa.Column(SafeText)                # what it shows (AI-written)
    understanding_hash = sa.Column(SafeString(64))     # of what the LLM read: written again when it changes
    understood_at = sa.Column(sa.DateTime)


class Doc(db.Model):  # type: ignore[name-defined]
    """A document or a site the agent may search: an uploaded text, Markdown or HTML file, or
    web pages fetched again every refresh_days days."""

    __tablename__ = "supagent_doc"
    id = sa.Column(sa.Integer, primary_key=True)
    kind = sa.Column(SafeString(8), default="upload")         # upload | url
    title = sa.Column(SafeString(255))
    url = sa.Column(SafeString(2000))
    category = sa.Column(SafeString(128))
    content = sa.Column(SafeText)                             # the text (pages joined)
    pages = sa.Column(sa.JSON)                               # [{url, title, chars}]
    max_pages = sa.Column(sa.Integer, default=1)
    refresh_days = sa.Column(sa.Integer, default=7)
    enabled = sa.Column(sa.Boolean, default=True)
    status = sa.Column(SafeString(16), default="new")         # new | ok | error
    error = sa.Column(SafeText)
    content_hash = sa.Column(SafeString(64))
    fetched_at = sa.Column(sa.DateTime)
    created_at = sa.Column(sa.DateTime, default=_now)
    created_by = sa.Column(SafeString(255))
    learned_hash = sa.Column(SafeString(64))                  # the content the agent read definitions from
    reader = sa.Column(SafeString(16))                        # 14: web (empty) | confluence | bitbucket
    auth = sa.Column(sa.JSON)                                 # 14: {"type": bearer | basic | header, "user", "header"}
    secret = sa.Column(encrypted_field_factory.create(sa.Text))   # 14: its token or password (SECRET_KEY-encrypted)


class Chunk(db.Model):  # type: ignore[name-defined]
    """One searchable piece of knowledge (a metric, an index, a note, a recipe, a memory, a part
    of a document), with its words (PostgreSQL full-text search) and its vector (the embedding
    model, float16) - no database extension needed."""

    __tablename__ = "supagent_chunk"
    id = sa.Column(sa.Integer, primary_key=True)
    ref = sa.Column(SafeString(128), unique=True, nullable=False)     # object:12, entry:3, doc:4#2...
    kind = sa.Column(SafeString(16), index=True)      # metric | index | note | rule | glossary | recipe | memory | doc
    source_id = sa.Column(sa.Integer, index=True)     # the learned database it is about (permission filter)
    database_id = sa.Column(sa.Integer, index=True)   # a recipe's database (permission filter)
    scope = sa.Column(SafeString(8), default="team")   # team | user
    user_id = sa.Column(sa.Integer, index=True)       # for scope user
    title = sa.Column(SafeString(512))
    text = sa.Column(SafeText)
    content_hash = sa.Column(SafeString(64))
    embed_model = sa.Column(SafeString(128))
    vector = sa.Column(sa.LargeBinary)                # float16, embed dimension
    updated_at = sa.Column(sa.DateTime, default=_now, onupdate=_now)


class Document(db.Model):  # type: ignore[name-defined]
    """Curated knowledge written by people (the catalog: descriptions, checks, glossary)."""

    __tablename__ = "supagent_document"
    key = sa.Column(SafeString(64), primary_key=True)          # catalog
    content = sa.Column(SafeText)
    updated_at = sa.Column(sa.DateTime, default=_now, onupdate=_now)
    updated_by = sa.Column(SafeString(255))


class LLMCall(db.Model):  # type: ignore[name-defined]
    """One call to the LLM (the admins' usage page): what it was for, for whom, its size and time."""
    __tablename__ = "supagent_llm_call"
    id = sa.Column(sa.Integer, primary_key=True)
    at = sa.Column(sa.DateTime, default=_now, index=True)
    task = sa.Column(SafeString(24), index=True)        # answer | learn | context | memory | helpful | tidy | catalog | test
    user_id = sa.Column(sa.Integer, index=True)         # the person an answer was for (none for the nightly work)
    message_id = sa.Column(sa.Integer)
    run_id = sa.Column(sa.Integer)
    model = sa.Column(SafeString(128))
    prompt_tokens = sa.Column(sa.Integer)               # the context sent (instructions, chat, knowledge, results)
    completion_tokens = sa.Column(sa.Integer)
    cached_tokens = sa.Column(sa.Integer)               # of the prompt, from the LLM server's prompt cache
    seconds = sa.Column(sa.Float)
    tools = sa.Column(sa.Integer)                       # tools offered with the call
    ok = sa.Column(sa.Boolean, default=True)
    error = sa.Column(SafeString(300))


class Usage(db.Model):  # type: ignore[name-defined]
    """What one answer took: its LLM calls (seconds, tokens, and how many prompt tokens the LLM
    server's prompt cache saved) and its tool calls (superset supagent stats)."""

    __tablename__ = "supagent_usage"
    message_id = sa.Column(sa.Integer, primary_key=True, autoincrement=False)
    user_id = sa.Column(sa.Integer)
    created_at = sa.Column(sa.DateTime, default=_now, index=True)
    seconds = sa.Column(sa.Float)                 # the whole answer
    llm_calls = sa.Column(sa.Integer)
    llm_seconds = sa.Column(sa.Float)
    prompt_tokens = sa.Column(sa.Integer)
    completion_tokens = sa.Column(sa.Integer)
    cached_tokens = sa.Column(sa.Integer)
    tool_calls = sa.Column(sa.Integer)
    tool_seconds = sa.Column(sa.Float)
    failed_calls = sa.Column(sa.Integer)
    nudges = sa.Column(sa.Integer)                # answers sent back to the LLM (no tool used, a step announced)


class ContextPage(db.Model):  # type: ignore[name-defined]
    """A page of the Context: what the system is, functionally and technically, written every night
    from the shared knowledge (documents, catalog, team memory, data dictionary, Helpful answers).
    Facts pages are written without the LLM; summary pages by the LLM from the evidence only (marked
    AI-written, with their sources). A page a person edited is never written over by the agent. It is
    shown only to the users who may query every database it draws from (database_ids)."""

    __tablename__ = "supagent_context"
    __table_args__ = (sa.UniqueConstraint("section", "slug", name="uq_supagent_context_page"),)
    id = sa.Column(sa.Integer, primary_key=True)
    section = sa.Column(SafeString(16), nullable=False)      # functional | technical
    slug = sa.Column(SafeString(128), nullable=False)
    title = sa.Column(SafeString(255), nullable=False)
    kind = sa.Column(SafeString(16), default="facts")         # facts (no LLM) | summary (LLM)
    content = sa.Column(SafeText)                             # Markdown
    sources = sa.Column(sa.JSON)                              # [{"ref": "doc:3", "title": ...}]
    database_ids = sa.Column(sa.JSON)                         # the databases it draws from
    input_hash = sa.Column(SafeString(64))                    # of its evidence: written again only when it changes
    author = sa.Column(SafeString(255), default="agent")      # agent | the person who edited it
    version = sa.Column(sa.Integer, default=1)
    llm_calls = sa.Column(sa.Integer, default=0)
    tokens = sa.Column(sa.Integer, default=0)
    created_at = sa.Column(sa.DateTime, default=_now)
    updated_at = sa.Column(sa.DateTime, default=_now)
    # 0.9.6: a change the agent proposes waits for a person's validation (one at a time: the next replaces it)
    proposed_content = sa.Column(SafeText)                    # the new Markdown proposed
    proposed_sources = sa.Column(sa.JSON)
    proposed_kind = sa.Column(SafeString(16))
    proposed_hash = sa.Column(SafeString(64))
    proposed_at = sa.Column(sa.DateTime)
    proposed_drop = sa.Column(sa.Boolean)                     # its subject is gone: removing it is proposed
    compared = sa.Column(sa.JSON)                             # {"added", "obsolete", "left_out", "replaced"}
    reviewed_by = sa.Column(SafeString(255))                  # who validated the content shown (None: not yet)
    reviewed_at = sa.Column(sa.DateTime)
    edited_by = sa.Column(SafeString(255))                    # who edited the agent's version before approving it


class Route(db.Model):  # type: ignore[name-defined]
    """What the decider showed for a question (the candidate tables with their features and scores), what
    it chose, what the answer's queries read, and what a person said of the answer: the gate learns from
    the confirmed ones (governed.gate)."""

    __tablename__ = "supagent_route"
    id = sa.Column(sa.Integer, primary_key=True)
    message_id = sa.Column(sa.Integer, index=True)    # the answer (no foreign key: old chats are purged)
    user_id = sa.Column(sa.Integer)
    question = sa.Column(SafeText)
    terms = sa.Column(SafeText)                     # the question's words (stems), space separated
    shown = sa.Column(sa.JSON)                      # [{"subject", "features", "score"}]
    chosen = sa.Column(sa.JSON)                     # subjects the decider chose
    used = sa.Column(sa.JSON)                       # subjects the queries of the answer read
    signal = sa.Column(SafeString(16))              # helpful | confirmed | clarified | not_helpful
    signal_at = sa.Column(sa.DateTime)
    created_at = sa.Column(sa.DateTime, default=_now)
    moa = sa.Column(SafeString(16), index=True)     # the router's route (supagent.router), other: the normal way
    moa_by = sa.Column(SafeString(16))              # llm | examples | admin example | fallback | off
    moa_confidence = sa.Column(SafeString(8))
    moa_followed = sa.Column(sa.Boolean)            # the execution kept to the route (only these teach)
    moa_detail = sa.Column(sa.JSON)                 # what the LLM said, the examples it was shown


class Facet(db.Model):  # type: ignore[name-defined]
    """A value of a category of the knowledge, in the deployment's own words: a subject, an application, a
    component (the aspect, functional or technical, is fixed). Seeded from what people wrote and from the data
    (approved), proposed by the LLM (used once an admin approves it)."""

    __tablename__ = "supagent_facet"
    __table_args__ = (sa.UniqueConstraint("facet", "value", name="uq_supagent_facet"),)
    id = sa.Column(sa.Integer, primary_key=True)
    facet = sa.Column(SafeString(24), nullable=False, index=True)   # aspect | subject | application | component
    value = sa.Column(SafeString(128), nullable=False)
    description = sa.Column(SafeText)
    synonyms = sa.Column(sa.JSON)
    status = sa.Column(SafeString(16), default="proposed")          # approved | proposed | rejected
    source = sa.Column(SafeString(16))                              # seed | data | llm | admin
    created_at = sa.Column(sa.DateTime, default=_now)
    reviewed_by = sa.Column(SafeString(255))
    reviewed_at = sa.Column(sa.DateTime)
    # 13: the values this one is part of (ids), in other categories or its own: a component of two applications,
    # an application of a subject. Its items count as about each of them too.
    parents = sa.Column(sa.JSON)
    # 13: what the LLM suggests about the value, waiting for an admin: {"parents": [ids it would be part of],
    # "same_as": id of an existing value naming the same thing (a merge)}
    suggested = sa.Column(sa.JSON)
    # 13: where the value comes from ("field NODE of jobs-* (OpenSearch)", "catalog category", "added by admin"...)
    origins = sa.Column(sa.JSON)


class Tag(db.Model):  # type: ignore[name-defined]
    """A knowledge item (entry:3, memory:5, doc:2, context:7, recipe:9, object:44) under a category value."""

    __tablename__ = "supagent_tag"
    __table_args__ = (sa.UniqueConstraint("ref", "facet_id", name="uq_supagent_tag"),)
    id = sa.Column(sa.Integer, primary_key=True)
    ref = sa.Column(SafeString(128), nullable=False, index=True)
    facet_id = sa.Column(sa.Integer, nullable=False, index=True)
    confidence = sa.Column(sa.Float)
    source = sa.Column(SafeString(16))                              # llm | admin | family
    status = sa.Column(SafeString(16), default="approved")          # approved | proposed | rejected
    created_at = sa.Column(sa.DateTime, default=_now)
    reviewed_by = sa.Column(SafeString(255))


class Link(db.Model):  # type: ignore[name-defined]
    """A relation between two knowledge items, or an item and a table (data:<database>:<name>), found by the LLM
    in the texts (about, depends_on, part_of, explains, runs_on), used once approved or confident."""

    __tablename__ = "supagent_link"
    __table_args__ = (sa.UniqueConstraint("a_ref", "b_ref", "kind", name="uq_supagent_link"),)
    id = sa.Column(sa.Integer, primary_key=True)
    a_ref = sa.Column(SafeString(128), nullable=False, index=True)
    b_ref = sa.Column(SafeString(128), nullable=False, index=True)
    kind = sa.Column(SafeString(24), nullable=False)
    confidence = sa.Column(sa.Float)
    source = sa.Column(SafeString(16))
    status = sa.Column(SafeString(16), default="approved")
    created_at = sa.Column(sa.DateTime, default=_now)
    reviewed_by = sa.Column(SafeString(255))
    note = sa.Column(SafeText)                  # 14: what the relation is, in a few words (15: the short explanation,
    #                                             shown when the link is clicked on the map)
    # 15: the long explanation: what to do when following it (what to check on the other part, what a problem there
    # does here), given to the agent with the system around a question
    detail = sa.Column(SafeText)
    evidence = sa.Column(SafeText)              # 15: where it was found (the sentence of a document, with its title)
    explained_by = sa.Column(SafeString(255))   # 15: who wrote the explanations: "llm" or the admin
    # 17: why removing it is proposed (what it was read from is gone, the data no longer shows it...): it stays in
    # use until a person approves the removal or keeps it
    proposed_drop = sa.Column(SafeText)
    proposed_drop_at = sa.Column(sa.DateTime)
    seen_at = sa.Column(sa.DateTime)            # 17: a link read from the data: when the data showed it last
    both_ways = sa.Column(sa.Boolean)           # 17: the link goes both ways (else from a to b)
    # 21: a link read from the data: "data|<object name>|<field or label A>|<field or label B>|<kind>" (the links
    # one pair of fields proposes are one group of To review)
    pattern = sa.Column(SafeString(255))


class Classified(db.Model):  # type: ignore[name-defined]
    """An item the LLM classified, with the hash of its text then: classified again only when it changes."""

    __tablename__ = "supagent_classified"
    ref = sa.Column(SafeString(128), primary_key=True)
    content_hash = sa.Column(SafeString(64))
    classified_at = sa.Column(sa.DateTime, default=_now)


class ItemUse(db.Model):  # type: ignore[name-defined]
    """A knowledge item given to the LLM for an answer (what the agent learned is ranked from it and from what
    people said of the answers)."""

    __tablename__ = "supagent_item_use"
    id = sa.Column(sa.Integer, primary_key=True)
    ref = sa.Column(SafeString(128), nullable=False, index=True)
    route_id = sa.Column(sa.Integer, index=True)
    message_id = sa.Column(sa.Integer, index=True)
    user_id = sa.Column(sa.Integer)
    how = sa.Column(SafeString(16))                                 # given | chosen | used
    created_at = sa.Column(sa.DateTime, default=_now, index=True)


class KUnit(db.Model):  # type: ignore[name-defined]
    """One unit of the team's documents the agent understands (0.10): a page of a wiki or a site, a file of a
    repository, an uploaded document: the part it belongs to, its outline (functions, classes, routes; headings), the
    facts it states (KFact) and, later, its summary; analysed again only when its text changes."""

    __tablename__ = "supagent_kunit"
    __table_args__ = (sa.UniqueConstraint("doc_id", "ukey", name="uq_supagent_kunit"),)
    id = sa.Column(sa.Integer, primary_key=True)
    doc_id = sa.Column(sa.Integer, sa.ForeignKey("supagent_doc.id", ondelete="CASCADE"), index=True)
    ukey = sa.Column(SafeString(512), nullable=False)        # its path in a repository, its page's id, its address
    kind = sa.Column(SafeString(16))                         # page | file | document
    title = sa.Column(SafeString(512))
    url = sa.Column(SafeString(2000))
    lang = sa.Column(SafeString(32))                         # python, java, yaml, markdown, wiki...
    owner = sa.Column(SafeString(255))                       # the part it belongs to (a service, a tool), when known
    chash = sa.Column(SafeString(40))                        # of its text: analysed again when it changes
    outline = sa.Column(sa.JSON)                             # [{"kind": "function", "name": ..., "line": ...}, ...]
    summary = sa.Column(SafeText)                            # what it is for (the LLM's, from its text only)
    summary_hash = sa.Column(SafeString(40))
    summarized_at = sa.Column(sa.DateTime)
    analysed_at = sa.Column(sa.DateTime)


class KFact(db.Model):  # type: ignore[name-defined]
    """A fact a unit states (0.10): a part calls, reads from, sends to, runs on another, is another's other name; a
    part emits a metric, writes an index, logs to it; with the line that says it, where it comes from (code, config,
    doc, wiki, diagram, inferred, llm) and how sure it is."""

    __tablename__ = "supagent_kfact"
    id = sa.Column(sa.Integer, primary_key=True)
    unit_id = sa.Column(sa.Integer, sa.ForeignKey("supagent_kunit.id", ondelete="CASCADE"), index=True)
    subject = sa.Column(SafeString(255), index=True)
    verb = sa.Column(SafeString(32))                         # calls | reads_from | sends_to | uses | runs_on | alias |
    obj = sa.Column(SafeString(512), index=True)             #   emits | writes | logs_to | watched_by | mentions
    obj_kind = sa.Column(SafeString(16))                     # part | host | index | metric
    obj_ref = sa.Column(SafeString(128))                     # object:<id> | facet:<id>, when known
    line = sa.Column(sa.Integer)
    quote = sa.Column(SafeString(400))
    source = sa.Column(SafeString(16))
    confidence = sa.Column(sa.Float)


class GrafanaAction(db.Model):  # type: ignore[name-defined]
    """(0.10.10, schema 19) An alert rule or a dashboard drafted for Grafana. Never written by the agent: an admin
    approves the draft in To review, then it is created in Grafana (a rule in the folder and group of the settings, a
    dashboard in the folder the draft names) and read back. The spec's hash ties the approval to what was shown; the
    UID comes from the draft's source (a team memory, a catalog entry) or its content, so that a second draft of the
    same thing finds the first."""

    __tablename__ = "supagent_grafana_action"
    id = sa.Column(sa.Integer, primary_key=True)
    kind = sa.Column(SafeString(16), default="create_rule")      # create_rule | create_dashboard
    status = sa.Column(SafeString(16), default="proposed", index=True)   # proposed | created | failed | rejected
    title = sa.Column(SafeString(190))
    grafana_uid = sa.Column(SafeString(40), index=True)     # the rule's or the dashboard's UID in Grafana
    spec = sa.Column(sa.JSON)                    # the typed rule or dashboard (what is written when approved)
    spec_hash = sa.Column(SafeString(64))
    source = sa.Column(SafeString(64), index=True)   # memory:<id> | catalog:<id> | chat
    source_text = sa.Column(SafeText)            # the rule as the team wrote it
    preview = sa.Column(sa.JSON)                 # the query's value when drafted, would it fire then, who is notified
    requested_by = sa.Column(SafeString(255))
    requested_at = sa.Column(sa.DateTime, default=_now)
    decided_by = sa.Column(SafeString(255))
    decided_at = sa.Column(sa.DateTime)
    result = sa.Column(sa.JSON)                  # the created rule read back, or the error


class DashItem(db.Model):  # type: ignore[name-defined]
    """(0.10.10, schema 20) A dashboard, a panel or a visualization of the team's Grafana or OpenSearch Dashboards, as
    last listed (Documents and sites), and whether the agent reads it. Not read (active False): no Context page, no
    explanation, left out of the search, of the agent's tools and of the panels watched. A Grafana panel is read when
    it and its dashboard are; an OpenSearch Dashboards visualization (one object, on any number of dashboards) when it
    is. A new item takes its source's default (dashlist.new_active). The flags outlive the listings: an item gone
    from its source keeps its flag (gone_at) should it come back."""

    __tablename__ = "supagent_dash_item"
    __table_args__ = (sa.UniqueConstraint("source", "ref", name="uq_supagent_dash_item"),)
    id = sa.Column(sa.Integer, primary_key=True)
    source = sa.Column(SafeString(16), nullable=False, index=True)   # grafana | osd
    kind = sa.Column(SafeString(16), nullable=False)          # dashboard | panel | visualization | search
    ref = sa.Column(SafeString(255), nullable=False)          # Grafana: <dashboard UID>, <UID>/<panel id>; OSD: its id
    parent = sa.Column(SafeString(190), index=True)           # a Grafana panel's dashboard UID
    title = sa.Column(SafeString(255))
    folder = sa.Column(SafeString(255))                       # Grafana: the folder's path; OSD: the index patterns
    type = sa.Column(SafeString(64))                          # the panel's or the visualization's type
    link = sa.Column(SafeString(1000))
    parents = sa.Column(sa.JSON)                              # OSD: the ids of the dashboards that show it
    children = sa.Column(sa.Integer)                          # a dashboard's panels or visualizations
    updated_at = sa.Column(sa.DateTime)                       # last modified in its source
    updated_by = sa.Column(SafeString(255))
    active = sa.Column(sa.Boolean, default=True)
    set_by = sa.Column(SafeString(255))                       # who set the flag last (empty: its source's default)
    set_at = sa.Column(sa.DateTime)
    seen_at = sa.Column(sa.DateTime)                          # last listed
    gone_at = sa.Column(sa.DateTime)                          # no longer in its source


class Overview(db.Model):  # type: ignore[name-defined]
    """(0.12.0) The overview: the system as its admin describes it (its projects, their parts, repositories, wiki
    spaces and links), drafted by the AI from what was learned, the admin's once saved. One row at most; an admin's
    only (never a search piece nor a Context page)."""

    __tablename__ = "supagent_overview"
    id = sa.Column(sa.Integer, primary_key=True)
    structure = sa.Column(sa.JSON)                           # {"projects": [...], "links", "apart", "rules", "notes"}
    content = sa.Column(SafeText)                            # the structure in Markdown
    author = sa.Column(SafeString(255))                      # "agent" for a draft never saved, else who saved it
    structure_hash = sa.Column(SafeString(64))
    draft = sa.Column(sa.JSON)                               # a newer draft of the AI beside the saved one
    draft_at = sa.Column(sa.DateTime)
    saved_at = sa.Column(sa.DateTime)
    saved_by = sa.Column(SafeString(255))
    llm_calls = sa.Column(sa.Integer)                        # of the last draft


class Triage(db.Model):  # type: ignore[name-defined]
    """(0.12.0) Where an item waiting in To review stands against the saved overview: fits, contradicts or unknown,
    with its group (the items decided together) and why; rows only, never a decision."""

    __tablename__ = "supagent_triage"
    id = sa.Column(sa.Integer, primary_key=True)
    item_ref = sa.Column(SafeString(64), unique=True, nullable=False)   # link:<id> | facet:<id> | tag:<id>
    verdict = sa.Column(SafeString(16))                                 # fits | contradicts | unknown
    group_key = sa.Column(SafeString(255), index=True)
    reason = sa.Column(SafeText)
    overview_hash = sa.Column(SafeString(64))                           # of the overview it was sorted against
    by = sa.Column(SafeString(8))                                       # rules | llm | none
    at = sa.Column(sa.DateTime, default=_now)


class BoardCard(db.Model):  # type: ignore[name-defined]
    """(0.13.0, schema 22) One dashboard, or one panel of a dashboard, of Superset, Grafana or OpenSearch Dashboards:
    what the light chat finds and reads. Written by light.cards.sync (at start, every hour, with the learning, with
    "Refresh"), so that a question never waits for a list of dashboards. `uses`: the metrics, indices and fields the
    panel reads (the relationships a question follows); `spec`: what reads its values."""

    __tablename__ = "supagent_board_card"
    __table_args__ = (sa.UniqueConstraint("system", "board", "panel", name="uq_supagent_board_card"),)
    id = sa.Column(sa.Integer, primary_key=True)
    system = sa.Column(SafeString(16), nullable=False, index=True)    # superset | grafana | osd
    board = sa.Column(SafeString(190), nullable=False)                # the dashboard's id in its system
    panel = sa.Column(SafeString(190), nullable=False, default="")    # the panel's id; "": the dashboard itself
    board_title = sa.Column(SafeString(255))
    folder = sa.Column(SafeString(255))
    title = sa.Column(SafeString(255))
    type = sa.Column(SafeString(64))
    about = sa.Column(SafeText)
    uses = sa.Column(sa.JSON)                  # ["metric:<name>", "index:<name>", "field:<index>/<field>"]
    spec = sa.Column(sa.JSON)
    link = sa.Column(SafeString(1000))
    place = sa.Column(sa.Integer)              # its order on the dashboard
    updated_at = sa.Column(sa.DateTime)        # last modified in its system
    seen_at = sa.Column(sa.DateTime, default=_now)


class Names(db.Model):  # type: ignore[name-defined]
    """(0.14.0, schema 23) All the names one label (of a source's metrics) or one field (of an index) holds, when they are
    things (servers, pods...) and more than the dictionary keeps with each label and field. Written by light.names."""

    __tablename__ = "supagent_names"
    __table_args__ = (sa.UniqueConstraint("source_id", "how", "parent", "name", name="uq_supagent_names"),)
    id = sa.Column(sa.Integer, primary_key=True)
    source_id = sa.Column(sa.Integer, nullable=False, index=True)
    how = sa.Column(SafeString(8), nullable=False)                    # label | field
    parent = sa.Column(SafeString(255), nullable=False, default="")   # the field's index
    name = sa.Column(SafeString(255), nullable=False)
    held = sa.Column(sa.JSON)
    total = sa.Column(sa.Integer, default=0)
    read_at = sa.Column(sa.DateTime, default=_now)


class Known(db.Model):  # type: ignore[name-defined]
    """(0.18.0) What the LLM chose for a question (the source, the calculation; no figure): the same words are answered without it (light.known)."""

    __tablename__ = "supagent_known"
    id = sa.Column(sa.Integer, primary_key=True)
    mark = sa.Column(SafeString(40), unique=True, index=True)      # of its words, without the dates and the names
    words = sa.Column(SafeText)
    question = sa.Column(SafeText)
    chosen = sa.Column(sa.JSON)                      # {"measures", "plan", "unused"}
    stamp = sa.Column(SafeString(80))                # what the team had written then
    used = sa.Column(sa.Integer, default=0)
    created_at = sa.Column(sa.DateTime, default=_now)


class Report(db.Model):  # type: ignore[name-defined]
    """(0.13.0, schema 22) A report a person asked for in the chat ("send me the production status every day at 8"):
    run once on each of its days by the beat task supagent.reports, as its owner; each run is an answer in the
    report's own conversation (its history), sent by e-mail too when asked."""

    __tablename__ = "supagent_report"
    id = sa.Column(sa.Integer, primary_key=True)
    user_id = sa.Column(sa.Integer, nullable=False, index=True)
    title = sa.Column(SafeString(255))
    hour = sa.Column(sa.Integer, nullable=False, default=8)
    minute = sa.Column(sa.Integer, nullable=False, default=0)
    days = sa.Column(sa.JSON)                  # [0..6], Monday 0; empty: every day
    boards = sa.Column(sa.JSON)                # [{"system", "board", "title"}]; empty: every dashboard read
    language = sa.Column(SafeString(16))       # English | French
    email = sa.Column(SafeString(255))         # empty: in the chat only
    enabled = sa.Column(sa.Boolean, default=True)
    conversation_id = sa.Column(sa.Integer)
    created_at = sa.Column(sa.DateTime, default=_now)
    last_day = sa.Column(SafeString(10))       # the local day it last ran for on schedule (once a day)
    last_at = sa.Column(sa.DateTime)
    last_status = sa.Column(SafeString(16))    # running | done | error
    last_error = sa.Column(SafeText)
    last_seconds = sa.Column(sa.Float)


TABLES = [Meta, Setting, Source, KObject, Relation, Run, Change, Conversation, Message, File, Example, Document,
          Entry, EntryVersion, Recipe, QueryStat, Memory, Doc, Chunk, Association, Usage, ContextPage, LLMCall,
          Route, Facet, Tag, Link, Classified, ItemUse, Note, ChartScan, KUnit, KFact, GrafanaAction, DashItem,
          Overview, Triage, BoardCard, Names, Report, Known]


def _add_missing_columns(engine: sa.engine.Engine) -> list[str]:
    """Columns of the models that an older version's tables lack, added (nullable ones only:
    later versions only ever add columns)."""
    added = []
    inspector = sa.inspect(engine)
    for model in TABLES:
        table = model.__table__
        have = {c["name"] for c in inspector.get_columns(table.name)}
        for col in table.columns:
            if col.name in have or col.primary_key:
                continue
            ddl = f"ALTER TABLE {table.name} ADD COLUMN {col.name} {col.type.compile(dialect=engine.dialect)}"
            with engine.begin() as conn:
                conn.execute(sa.text(ddl))
            added.append(f"{table.name}.{col.name}")
    return added


def _restem() -> None:
    """0.4.0: words are stemmed further (failed, failure -> fail): the words stored by an older
    version (learned answers, associations) are stemmed again; associations that become the
    same are merged."""
    from supagent.knowledge.describe import stem

    for r in db.session.query(Recipe):
        new = " ".join(sorted({stem(w) for w in (r.words or "").split()}))
        if new != (r.words or ""):
            r.words = new
    db.session.flush()
    rows = db.session.query(Association).order_by(Association.id).all()
    kept: dict[tuple, Association] = {}
    for a in rows:
        key = (stem(a.word or "")[:64], a.database_id, a.kind, a.parent or "", a.name)
        if key in kept:                                  # "failed" and "failure" -> one "fail"
            k = kept[key]
            k.uses = (k.uses or 0) + (a.uses or 0)
            k.messages = (list(k.messages or []) + list(a.messages or []))[-50:]
            db.session.delete(a)
            continue
        kept[key] = a
    db.session.flush()
    for key, a in kept.items():
        if a.word != key[0]:
            a.word = key[0]
    db.session.flush()


def _rename_classification(old: str, new: str) -> None:
    """0.8: the catalog's "note" entries are "guide" entries (the users' quick notes are the notes): the entries,
    their history and their search pieces (the knowledge store follows: store_kinds)."""
    db.session.query(Entry).filter(Entry.classification == old).update({Entry.classification: new},
                                                                       synchronize_session=False)
    db.session.query(EntryVersion).filter(EntryVersion.classification == old).update(
        {EntryVersion.classification: new}, synchronize_session=False)
    db.session.query(Chunk).filter(Chunk.kind == old, Chunk.ref.like("entry:%")).update(
        {Chunk.kind: new}, synchronize_session=False)
    db.session.flush()
    _RENAMED_KINDS.append((old, new))


_RENAMED_KINDS: list[tuple[str, str]] = []     # done by this upgrade: the knowledge store follows after the commit


def store_kinds() -> int:
    """The knowledge store's pieces of the kinds renamed by this upgrade (rows changed; 0 without a store)."""
    if not _RENAMED_KINDS:
        return 0
    from supagent.knowledge import pgstore

    n = 0
    for old, new in _RENAMED_KINDS:
        n += pgstore.rename_kind(old, new, "entry:")
    _RENAMED_KINDS.clear()
    return n


def _link_notes_as_evidence() -> None:
    """0.9: a link the LLM proposed from a text kept the sentence that says it as its note; the note is now the
    short explanation shown on the map, the sentence its evidence (the explanations are written by the next
    classification)."""
    for x in db.session.query(Link).filter(Link.source == "llm", Link.note.isnot(None)):
        if len(x.note or "") > 120 and not x.evidence:
            x.evidence, x.note = x.note, None
    db.session.flush()


def _parts_as_links() -> int:
    """0.9.6: what a value was part of (Facet.parents, and the parents the LLM or the data suggested) becomes links
    of kind part_of between the values, approved and proposed (the column is kept as it was, no longer read: an
    older version still finds what it wrote). Counted."""
    n = 0
    have = {(a, b) for a, b in db.session.query(Link.a_ref, Link.b_ref).filter(Link.kind == "part_of")}
    rows = db.session.query(Facet).filter(sa.or_(Facet.parents.isnot(None), Facet.suggested.isnot(None))).all()
    ids = {f.id for f in db.session.query(Facet.id)}
    for f in rows:
        sug = f.suggested if isinstance(f.suggested, dict) else {}
        said = sug.get("from") if isinstance(sug.get("from"), dict) else {}
        for status, parents in (("approved", f.parents), ("proposed", sug.get("parents")),
                                ("rejected", sug.get("declined"))):
            for p in parents if isinstance(parents, list) else []:
                if not str(p).isdigit() or int(p) == f.id or int(p) not in ids:
                    continue
                key = (f"facet:{f.id}", f"facet:{int(p)}")
                if key in have:
                    continue
                have.add(key)
                # a proposed value's parts were approved with it: proposed with it now
                st = "proposed" if status == "approved" and f.status == "proposed" else status
                db.session.add(Link(a_ref=key[0], b_ref=key[1], kind="part_of", status=st,
                                    source=f.source if f.source in ("llm", "data", "admin") else "admin",
                                    evidence=str(said.get(str(p)) or "")[:2000] or None))
                n += 1
        if sug.get("parents") or sug.get("declined") or sug.get("from"):
            f.suggested = {k: v for k, v in sug.items() if k not in ("parents", "declined", "from")} or None
    db.session.flush()
    return n


def create_or_upgrade() -> tuple[int, int]:
    """Create the missing tables and columns and record the schema version; (version before, after)."""
    engine = db.engine
    for model in TABLES:
        model.__table__.create(bind=engine, checkfirst=True)
    _add_missing_columns(engine)
    row = db.session.get(Meta, "schema_version")
    before = int(row.value) if row else 0
    if 0 < before < 3:
        # 0.2.2: learned answers come only from Helpful. A 0.2.1 "confirmed" answer with
        # confirmations was marked Helpful by users: it now waits for an admin ("helpful"); one
        # without was confirmed by an admin and stays. Answers saved by themselves ("auto") are
        # kept but no longer listed nor used (superset supagent remove-auto-learned deletes them).
        for r in db.session.query(Recipe).filter(Recipe.status == "confirmed"):
            if r.confirmations:
                r.status = "helpful"
    if 0 < before < 4:
        _restem()
    if 0 < before < 14:
        _rename_classification("note", "guide")
    if 0 < before < 15:
        _link_notes_as_evidence()
    if 0 < before < 17:
        _parts_as_links()
    after = max(before, SCHEMA_VERSION)    # never lowered: a newer version's tables (a rollback) keep its version, so
    if row is None:                         # its upgrade again runs none of the older migrations once more
        db.session.add(Meta(key="schema_version", value=str(after)))
    else:
        row.value = str(after)
    db.session.commit()
    return before, after


from supagent.knowledge import pagecache as _pagecache  # noqa: E402,F401  (0.10.9.1: the pages' change stamp, every process)
