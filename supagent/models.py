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


class Entry(db.Model):  # type: ignore[name-defined]
    """One piece of the catalog, edited on its own: a glossary, one index, a group of metrics,
    rules for the agent, guides. Deleting is soft; every change is
    kept in supagent_entry_version."""

    __tablename__ = "supagent_entry"
    id = sa.Column(sa.Integer, primary_key=True)
    title = sa.Column(SafeString(255), nullable=False)
    classification = sa.Column(SafeString(32), nullable=False)    # glossary | index | metrics | rule | guide |
    #                                                              formula | map | routing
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
    """Curated knowledge written by people (the catalog: descriptions, glossary)."""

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


TABLES = [Meta, Setting, Source, KObject, Run, Change, Conversation, Message, File, Document, Entry, EntryVersion, Doc, Chunk, Usage, LLMCall,
          Note, DashItem, BoardCard, Names, Report, Known]
# (0.19.0) the tables of the full agent, removed in 0.19.0: no code reads or writes them. They stay in the database, with what they hold, until
# `superset supagent old-tables --drop`; what refers to another table comes first
OLD_TABLES = ("supagent_kfact", "supagent_kunit", "supagent_relation", "supagent_example", "supagent_recipe", "supagent_query_stat", "supagent_memory",
              "supagent_association", "supagent_context", "supagent_route", "supagent_tag", "supagent_link", "supagent_facet", "supagent_classified",
              "supagent_item_use", "supagent_chart_scan", "supagent_grafana_action", "supagent_overview", "supagent_triage")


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


def create_or_upgrade() -> tuple[int, int]:
    """Create the missing tables and columns and record the schema version; (version before, after)."""
    engine = db.engine
    for model in TABLES:
        model.__table__.create(bind=engine, checkfirst=True)
    _add_missing_columns(engine)
    row = db.session.get(Meta, "schema_version")
    before = int(row.value) if row else 0
    if 0 < before < 14:
        _rename_classification("note", "guide")
    after = max(before, SCHEMA_VERSION)    # never lowered: a newer version's tables (a rollback) keep its version, so
    if row is None:                         # its upgrade again runs none of the older migrations once more
        db.session.add(Meta(key="schema_version", value=str(after)))
    else:
        row.value = str(after)
    db.session.commit()
    return before, after


def old_tables() -> dict[str, int]:
    """The tables of the full agent (removed in 0.19.0) that are still in the database, with their rows."""
    inspector = sa.inspect(db.engine)
    there = set(inspector.get_table_names())
    with db.engine.connect() as con:
        return {t: int(con.execute(sa.text(f"SELECT count(*) FROM {t}")).scalar() or 0) for t in OLD_TABLES if t in there}


def drop_old_tables() -> dict[str, int]:
    """Those tables dropped, with what they held; the ones dropped. supagent 0.18.0 makes them again, empty, at its `init`."""
    found = old_tables()
    with db.engine.begin() as con:
        for t in found:
            con.execute(sa.text(f"DROP TABLE {t}"))
    return found
