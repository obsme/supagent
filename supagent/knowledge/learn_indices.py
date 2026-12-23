"""Learning the indices of an OpenSearch database (osagg), gently.

Every run (cheap): the list of indices, aliases and data streams, and their field mappings.
Dated or rolled-over indices (logs-otel-2026.09.27, app-logs-2026.09, traces-000123...) are
one family, learned through its latest member and queried with its pattern (logs-otel-*):
they are not new every day and gone the next.

Profiles (for the indices that are due: new ones, then each on its day of the rolling cycle of
learn.profile_every_days days): on a sample of learn.sample_docs documents per shard, for
every field its fill rate, distinct values, ranges and, when a keyword has at most 1,000
values, the values themselves; the fields are asked learn.fields_per_request at a time (an
OTel index with hundreds of attributes costs several small requests, not one huge one).

Every request goes through the throttle (rate limit, breaker): see throttle.py.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import time
from typing import Any

from superset import db

from supagent import settings
from supagent.knowledge.containers import one_table_each
from supagent.knowledge.learn_metrics import due
from supagent.knowledge.store import mark_gone, matches, upsert
from supagent.knowledge.throttle import Proxy, SourceStopped, Throttle
from supagent.models import KObject, Run, Source

log = logging.getLogger(__name__)
VALUES_KEPT = 1000
# a date or a rollover counter at the end of an index name
ROLLOVER = re.compile(r"^(?P<base>.+?)[-_.](?:\d{4}[.\-_]?\d{2}(?:[.\-_]?\d{2})?(?:[.\-_]?\d{2})?|\d{6})$")


def family_of(name: str) -> str | None:
    """logs-otel-2026.09.27 -> logs-otel-*, traces-000123 -> traces-*, else None."""
    if name.startswith("."):
        return None
    m = ROLLOVER.match(name)
    return f"{m.group('base')}-*" if m and not m.group("base").endswith("*") else None


def group_indices(names: list[str]) -> tuple[dict[str, str], dict[str, list[str]]]:
    """(object name -> index to profile, family pattern -> members). A pattern is used only when
    at least two indices share it; the latest member (by name: dates and counters sort) is read."""
    families: dict[str, list[str]] = {}
    for n in names:
        fam = family_of(n)
        if fam:
            families.setdefault(fam, []).append(n)
    families = {f: sorted(m) for f, m in families.items() if len(m) >= 2}
    in_family = {n for members in families.values() for n in members}
    objects = {n: n for n in names if n not in in_family}
    for fam, members in families.items():
        objects[fam] = members[-1]
    return objects, families


def _ms_to_iso(v: Any, tz: Any = None) -> str | None:
    """Epoch ms -> local time of the database (osagg's timezone), as its SQL shows it."""
    if v is None:
        return None
    t = dt.datetime.fromtimestamp(float(v) / 1000, dt.timezone.utc)
    if tz is None:
        return t.strftime("%Y-%m-%d %H:%M UTC")
    return t.astimezone(tz).strftime("%Y-%m-%d %H:%M")


# the labels a business-date label takes (osagg 0.2.15: D labels only), and how versions before 0.10.8.1 wrote them
LABELS, OLD_LABELS = " (D, D-1, D-2...: working days back)", " (D, D-1, W-1, Y-1...)"


def computed_text(f: Any) -> str:
    """What a column the connector computes is (osagg's business-date label and time)."""
    kind, *args = str(f.virtual).split(":")
    if kind == "shift" and len(args) >= 2:
        return f"computed by the connector: {args[1]} moved onto the D-1 position date of {args[0]}"
    return f"computed by the connector: the business-day label of {args[0] if args else 'a date'}{LABELS}"


def computed_help(text: str) -> str:
    """What a computed column is, as its description: the connector knows it; the LLM, shown a column with no
    value of its own, guesses (a business-date label described as "the status of a run")."""
    text = str(text or "").strip()
    return text[:1].upper() + text[1:] if text else ""


def _field_facts(ftype: Any, st: dict[str, Any]) -> dict[str, Any]:
    facts: dict[str, Any] = {"data_type": ftype, "stats": st}
    if st.get("computed"):
        facts["backend_help"] = computed_help(st["computed"])
    return facts


def describe_computed(source_id: int) -> int:
    """The computed columns of a database whose description the LLM wrote and nobody verified: what the
    connector says they are instead. Returns how many were corrected. A label's text as an earlier version wrote
    it (W-1, Y-1: no such label since osagg 0.2.15) is the current one at once, not at the index's next profile."""
    n = 0
    for f in db.session.query(KObject).filter(KObject.source_id == source_id, KObject.kind == "field",
                                              KObject.gone_at.is_(None)):
        text = str((f.stats or {}).get("computed") or "")
        if text.endswith(OLD_LABELS):
            f.stats = {**(f.stats or {}), "computed": text[:-len(OLD_LABELS)] + LABELS}
            if (f.backend_help or "").endswith(OLD_LABELS):
                f.backend_help = f.backend_help[:-len(OLD_LABELS)] + LABELS
        said = computed_help((f.stats or {}).get("computed"))
        if said and not f.verified and f.description_source in (None, "", "llm", "backend") and f.description != said:
            f.description, f.description_source, n = said, "backend", n + 1
    return n


def computed_fields(conn: Any, index: str) -> dict[str, dict[str, Any]]:
    """The columns the connector computes for an index (none: no request)."""
    if not (getattr(conn, "label_column", None) or getattr(conn, "label_time_column", None)):
        return {}
    meta = conn.table_meta(index)
    return {f.name: {"type": f.sql_type.lower(), "computed": computed_text(f)}
            for f in (meta.fields.values() if meta is not None else []) if f.virtual}


def dataset_time_field(database_id: int, names: tuple[str, ...]) -> str | None:
    """The main time column the team chose for this index in Superset (a physical dataset of the same name), or
    None: it says the time of the records better than any rule on the names of the date fields."""
    from superset.connectors.sqla.models import SqlaTable

    for t in db.session.query(SqlaTable).filter(SqlaTable.database_id == database_id,
                                                SqlaTable.table_name.in_(list(names)), SqlaTable.sql.is_(None)):
        if t.main_dttm_col:
            return str(t.main_dttm_col)
    return None


def prefer_dataset_time(info: dict[str, Any], fstats: dict[str, dict[str, Any]], database_id: int,
                        names: tuple[str, ...]) -> None:
    """The index's time field: its dataset's main time column when there is one and it is a date field of the index
    (the first date field in name order said only "a" date: DELIVERED_TIME for shipments, FIRST_RESPONSE_TIME
    for tickets)."""
    if not info.get("time_field"):
        return
    chosen = dataset_time_field(database_id, names)
    if chosen and chosen != info["time_field"] and (fstats.get(chosen) or {}).get("type") in ("date", "date_nanos"):
        info["time_field"] = chosen
        info["time_range"] = [fstats[chosen].get("min"), fstats[chosen].get("max")]
        info["time_field_from"] = "dataset"


def dataset_time_now(obj: KObject, source: Source, database_id: int, names: tuple[str, ...]) -> bool:
    """An index not due for its profile: its time field follows its dataset's main time column at once (chosen
    since its profile, or learned before 0.7), from its fields as learned. True when it changed."""
    stats = dict(obj.stats or {})
    if not stats.get("time_field"):
        return False
    fstats = {f.name: {**(f.stats or {}), "type": f.data_type} for f in db.session.query(KObject).filter_by(
        source_id=source.id, kind="field", parent=obj.name, gone_at=None)}
    before = stats["time_field"]
    prefer_dataset_time(stats, fstats, database_id, names)
    if stats["time_field"] == before:
        return False
    obj.stats = stats
    return True


PAIR_FIELDS = 6          # pairs of category fields read per index
PAIR_TERMS = 200         # values of each field in a pair


def category_pairs(conn: Any, index: str, fields: list[Any], sample_docs: int) -> list[dict[str, Any]]:
    """Two fields of one index that feed two categories (categories.fields: APPLICATION and NODE...): which values
    go together in its documents (the profile's sample), the wider category's field first. The categories learn
    from them what is part of what (proposed to an admin, never applied alone)."""
    from supagent.knowledge.facets import field_matches, field_rules, rank

    rules = field_rules()
    if not rules:
        return []
    cats = []
    for f in fields:
        if f.sql_type != "VARCHAR" or not f.agg_field:
            continue
        cat = next((c for c, rx in rules if field_matches(rx, f.name)), None)
        if cat is not None:
            cats.append((cat, f))
    out: list[dict[str, Any]] = []
    for i, first in enumerate(cats):
        for second in cats[i + 1:]:
            if first[0] == second[0] or len(out) >= PAIR_FIELDS:
                continue
            (pc, pf), (cc, cf) = (second, first) if rank(second[0]) < rank(first[0]) else (first, second)   # (0.14.2: swapped
            #                       in the loop's own names, the fields after it were paired with the wrong one)
            body = {"size": 0, "terminate_after": sample_docs, "aggs": {"p": {
                "terms": {"field": pf.agg_field, "size": PAIR_TERMS},
                "aggs": {"c": {"terms": {"field": cf.agg_field, "size": PAIR_TERMS}}}}}}
            try:
                res = conn.transport.search(index, body)
            except SourceStopped:
                raise
            except Exception:  # pylint: disable=broad-except
                continue
            rows = []
            for b in ((res.get("aggregations") or {}).get("p") or {}).get("buckets") or []:
                for c in (b.get("c") or {}).get("buckets") or []:
                    rows.append([str(b["key"]), str(c["key"]), int(c["doc_count"])])
            if rows:
                out.append({"parent": [pc, pf.name], "child": [cc, cf.name], "pairs": rows[:5000],
                            "at": __import__("datetime").datetime.utcnow().isoformat(timespec="seconds")})
    return out


def profile_index(conn: Any, index: str, meta: Any) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    sample_docs = int(settings.get("learn.sample_docs"))
    per_request = max(5, int(settings.get("learn.fields_per_request")))
    tz = getattr(conn, "tz", None)
    fields = [f for f in meta.fields.values() if not f.virtual and f.agg_field and f.name != "_id"]
    fstats: dict[str, dict[str, Any]] = {f.name: {"type": f.os_type} for f in fields}
    sampled = 0
    small: list[Any] = []
    for i in range(0, len(fields), per_request):
        batch = fields[i:i + per_request]
        # the documents the aggregations saw (with terminate_after, hits.total counts others)
        aggs: dict[str, Any] = {"_seen": {"filter": {"match_all": {}}}}
        for f in batch:
            aggs[f"n:{f.name}"] = {"value_count": {"field": f.agg_field}}
            if f.sql_type == "VARCHAR":
                aggs[f"c:{f.name}"] = {"cardinality": {"field": f.agg_field, "precision_threshold": 3000}}
            elif f.is_numeric or f.is_date:
                aggs[f"s:{f.name}"] = {"stats": {"field": f.agg_field}}
        res = conn.transport.search(index, {"size": 0, "terminate_after": sample_docs, "aggs": aggs,
                                            "timeout": f"{int(settings.get('learn.request_timeout'))}s"})
        aggr = res.get("aggregations") or {}
        seen = (aggr.get("_seen") or {}).get("doc_count") or 0
        sampled = max(sampled, seen)
        for f in batch:
            st = fstats[f.name]
            count = (aggr.get(f"n:{f.name}") or {}).get("value")
            if seen and count is not None:
                st["filled_pct"] = round(100.0 * count / seen, 1)
            if f.sql_type == "VARCHAR":
                card = (aggr.get(f"c:{f.name}") or {}).get("value")
                st["cardinality"] = card
                if card is not None and card <= VALUES_KEPT:
                    small.append(f)
            else:
                s = aggr.get(f"s:{f.name}") or {}
                if s.get("count"):
                    if f.is_date:
                        st.update(min=_ms_to_iso(s.get("min"), tz), max=_ms_to_iso(s.get("max"), tz))
                    else:
                        st.update(min=s.get("min"), max=s.get("max"), avg=round(s.get("avg") or 0, 4))
    for i in range(0, len(small), per_request):
        batch = small[i:i + per_request]
        terms = {f"t:{f.name}": {"terms": {"field": f.agg_field, "size": VALUES_KEPT + 1}} for f in batch}
        tres = conn.transport.search(index, {"size": 0, "terminate_after": sample_docs, "aggs": terms})
        for f in batch:
            buckets = ((tres.get("aggregations") or {}).get(f"t:{f.name}") or {}).get("buckets") or []
            fstats[f.name]["values"] = sorted(str(b["key"]) for b in buckets)
            fstats[f.name]["top"] = [[str(b["key"]), b["doc_count"]] for b in buckets[:12]]
    info: dict[str, Any] = {"sampled_docs": sampled, "profiled_on": dt.date.today().isoformat(),
                            "profiled_at": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")}
    pairs = category_pairs(conn, index, fields, sample_docs)
    if pairs:
        info["category_pairs"] = pairs
    try:
        full = conn.transport.search(index, {"size": 0, "track_total_hits": True})
        info["docs"] = full["hits"]["total"]["value"]
    except SourceStopped:
        raise
    except Exception:  # pylint: disable=broad-except
        pass
    for f in meta.fields.values():            # computed by the connector (osagg): usable in SQL, not stored
        if f.virtual and f.name not in fstats:
            fstats[f.name] = {"type": f.sql_type.lower(), "computed": computed_text(f)}
    dates = [f for f in fields if f.is_date]
    if dates:
        tf = next((f for f in dates if re.search(r"timestamp|time|date", f.name, re.I)), dates[0])
        info["time_field"] = tf.name
        info["time_range"] = [fstats[tf.name].get("min"), fstats[tf.name].get("max")]
        if tz is not None:
            info["timezone"] = str(tz)
    return info, fstats


def learn_indices(run: Run, source: Source, database: Any, deadline: float, progress: Any = None,
                  only: list[str] | None = None) -> dict[str, Any]:
    """Learn the indices of an osagg database until `deadline`. (0.13.0) `only`: these tables, already listed by the light
    learning, the others not looked at."""
    from supagent.tools import _connection

    include, exclude = settings.get("learn.indices"), settings.get("learn.indices_exclude")
    limit = int(settings.get("learn.max_objects"))
    every = int(settings.get("learn.profile_every_days"))
    throttle = Throttle(int(settings.get("learn.max_requests_per_minute")), int(settings.get("learn.stop_after_errors")),
                        name=database.database_name)
    conn = _connection(database, extract=False)
    conn.transport = Proxy(conn.transport, throttle, ("search", "count", "get_mapping", "list_tables"))
    out: dict[str, Any] = {"indices": 0, "profiled": 0, "fields": 0, "not_due": 0, "complete": True}
    if progress is not None:
        progress(phase="indices and fields")
    today = dt.date.today()
    families: dict[str, list[str]] = {}
    try:
        # a pattern (osagg-lab-*) is a table over several indices: its fields are the indices' own
        names = [n for n in conn.list_tables() if matches(n, include, exclude) and not any(c in n for c in "*?[")]
        listed_all = len(names) <= limit
        if not listed_all:
            names, out["complete"] = names[:limit], False
        if settings.get("learn.group_rollover"):
            objects, families = group_indices(names)
        else:
            objects = {n: n for n in names}
        known = {o.name: o for o in db.session.query(KObject).filter_by(source_id=source.id, kind="index")}
        said: dict[str, dict[str, Any]] = {}
        if settings.get("learn.one_table_each"):       # names of the same documents: one table (0.9.5)
            try:
                objects, said = one_table_each(conn, objects, families, {n for n, o in known.items() if o.gone_at is None},
                                               _dataset_tables(database.id))
            except SourceStopped:
                raise
            except Exception as ex:  # pylint: disable=broad-except   (each name a table, as before)
                log.warning("supagent learn: one table each: %s", ex)
            out["same_documents"] = sum(len(s.get("names") or []) + len(s.get("parts") or []) for s in said.values())
        out["computed_described"] = describe_computed(source.id)      # (what the connector says of its own columns)
        if only is not None:                           # (0.13.0) what the dashboards show
            wanted = set(only)
            objects, listed_all = {n: i for n, i in objects.items() if n in wanted}, False
        seen_idx = {("", n) for n in objects}          # the listing is complete: gone indices are known
        seen_fields: set[tuple[str, str]] = set()

        def keep_fields(obj_name: str) -> None:
            """Not profiled this time: its fields stay as they are."""
            seen_fields.update((obj_name, f.name) for f in db.session.query(KObject).filter_by(
                source_id=source.id, kind="field", parent=obj_name))

        order = sorted(objects, key=lambda n: (n in known, ((known[n].stats or {}).get("profiled_on") or "")
                                               if n in known else ""))
        for obj_name in order:
            index = objects[obj_name]
            old = known.get(obj_name)
            out["indices"] += 1
            if time.time() >= deadline or not due(obj_name, old.stats if old is not None else None, every, today):
                if time.time() >= deadline:
                    out["complete"] = False
                keep_fields(obj_name)
                if old is not None and time.time() < deadline and not any(
                        (f.stats or {}).get("computed") for f in db.session.query(KObject).filter_by(
                            source_id=source.id, kind="field", parent=obj_name)):
                    try:                               # learned before they were: at once, not at the next profile
                        for fname, st in computed_fields(conn, index).items():
                            ftype = st.pop("type", None)
                            upsert(run, source, "field", obj_name, fname, _field_facts(ftype, st))
                            seen_fields.add((obj_name, fname))
                            out["fields"] += 1
                    except SourceStopped:
                        raise
                    except Exception as ex:  # pylint: disable=broad-except
                        log.info("supagent learn: computed columns of %s: %s", index, ex)
                if old is None:
                    upsert(run, source, "index", "", obj_name, {"stats": _said({**_family_info(obj_name, families, index)},
                                                                               said.get(obj_name))})
                else:
                    from supagent.knowledge.deactivate import alive

                    old.last_seen = dt.datetime.utcnow()
                    alive(old)                     # (0.10.9.1) a deactivated index stays deactivated
                    st = _part_times(conn, _said(dict(old.stats or {}), said.get(obj_name)), None)
                    if st != (old.stats or {}):
                        old.stats = st
                    dataset_time_now(old, source, database.id, (index, obj_name))
                    out["not_due"] += 1
                db.session.commit()
                continue
            try:
                meta = conn.table_meta(index)
                info, fstats = profile_index(conn, index, meta) if meta is not None else (None, None)
            except SourceStopped:
                raise
            except Exception as ex:  # pylint: disable=broad-except
                log.warning("supagent learn: index %s: %s", index, ex)
                out.setdefault("errors", {})[obj_name] = str(ex)[:300]
                info = None
            if info is None:
                keep_fields(obj_name)
                continue
            prefer_dataset_time(info, fstats, database.id, (index, obj_name))
            info.update(_family_info(obj_name, families, index))
            # how much and since when, exactly: the whole family's (its fields are its latest index's); and for any
            # table, the sample (the first documents of each shard) ends before the latest document (0.9.5: a data
            # stream or a big index was told to end hours or days before its last document)
            if info.get("time_field"):
                try:
                    span = family_span(conn, obj_name if info.get("family") else index, info["time_field"], meta)
                except SourceStopped:
                    raise
                except Exception as ex:  # pylint: disable=broad-except
                    log.info("supagent learn: the time range of %s: %s", obj_name, ex)
                    span = None
                if span and info.get("family"):
                    info.update(latest_docs=info.get("docs"), latest_range=info.get("time_range"), **span)
                elif span:
                    info.update(**span)
            info = _part_times(conn, _said(info, said.get(obj_name)), meta)
            upsert(run, source, "index", "", obj_name, {"stats": info})
            out["profiled"] += 1
            for fname, st in fstats.items():
                ftype = st.pop("type", None)
                upsert(run, source, "field", obj_name, fname, _field_facts(ftype, st))
                seen_fields.add((obj_name, fname))
                out["fields"] += 1
            db.session.commit()
        if listed_all:
            out["gone"] = mark_gone(run, source, "index", seen_idx) + mark_gone(run, source, "field", seen_fields)
        db.session.commit()
    except SourceStopped as ex:
        db.session.commit()
        out.update(complete=False, stopped=str(ex))
    finally:
        conn.close()
    out["families"] = len(families)
    out.update(throttle.stats())
    return out


def family_span(conn: Any, pattern: str, time_field: str, meta: Any) -> dict[str, Any] | None:
    """The documents and the time range of a whole table, exactly: a family (fluentbit-*: one index a day) whose
    fields are learned through its latest member (0.9.5: the agent was told the latest day's count and hours, as if
    the family began that morning), a data stream, an alias or an index (the profile's sample stops at the first
    documents of each shard: its latest document is not the table's)."""
    f = (getattr(meta, "fields", None) or {}).get(time_field)
    field = getattr(f, "agg_field", None) or time_field
    res = conn.transport.search(pattern, {"size": 0, "track_total_hits": True,
                                          "aggs": {"lo": {"min": {"field": field}}, "hi": {"max": {"field": field}}}})
    docs = ((res.get("hits") or {}).get("total") or {}).get("value")
    aggs = res.get("aggregations") or {}
    lo, hi = (aggs.get("lo") or {}).get("value"), (aggs.get("hi") or {}).get("value")
    if docs is None or lo is None or hi is None:
        return None
    tz = getattr(conn, "tz", None)
    return {"docs": int(docs), "time_range": [_ms_to_iso(lo, tz), _ms_to_iso(hi, tz)]}


CONTAINER_KEYS = ("data_stream", "alias", "names", "parts")


def _said(st: dict[str, Any], said: dict[str, Any] | None) -> dict[str, Any]:
    """A table's statistics with what its container is (a data stream, an alias, its other names, its parts) as
    learned now: what is no longer so is dropped."""
    for k in CONTAINER_KEYS:
        if said and k in said:
            st[k] = said[k]
        else:
            st.pop(k, None)
    return st


def _part_times(conn: Any, st: dict[str, Any], meta: Any) -> dict[str, Any]:
    """Since when each alias on a part of a table holds documents (a write alias: since the last rollover)."""
    for part in st.get("parts") or []:
        if not st.get("time_field"):
            break
        try:
            span = family_span(conn, part["name"], st["time_field"], meta)
        except SourceStopped:
            raise
        except Exception:  # pylint: disable=broad-except
            span = None
        if span and span["time_range"][0]:
            part["from"] = span["time_range"][0]
    return st


def _dataset_tables(database_id: int) -> set[str]:
    from superset.connectors.sqla.models import SqlaTable

    return {t for (t,) in db.session.query(SqlaTable.table_name).filter(SqlaTable.database_id == database_id)}


def _family_info(obj_name: str, families: dict[str, list[str]], index: str) -> dict[str, Any]:
    members = families.get(obj_name)
    if not members:
        return {}
    return {"family": True, "members": len(members), "latest": index, "first": members[0]}
