"""The period of the question is the period of the queries: a date or a period in the question needs a filter
on the time of the data (the index's time field, ts for metrics), not on business dates unless asked; one
whole day needs the whole of that day. Sent back once. A reply to the agent's question back comes with the
question it answers; a chart asked for the top N that shows more is said NOT DONE; "n1-n5" of given names
is not a name of the model's own."""

from __future__ import annotations

import json

from test_knowledge import world  # noqa: F401  (the fixture)


def test_a_range_of_given_names_is_not_a_name_of_its_own():
    from supagent.grounding import ungrounded

    msgs = [{"role": "user", "content": "Which nodes?"},
            {"role": "tool", "content": json.dumps({"rows": [{"node": f"n{i}"} for i in range(1, 6)]})}]
    assert ungrounded("The nodes are n1-n5.", msgs) == []
    assert ungrounded("The nodes are n1-n9.", msgs) == ["n1-n9"]


def test_an_index_takes_its_datasets_main_time_column(world):
    from superset.connectors.sqla.models import SqlaTable
    from superset.extensions import db
    from superset.models.core import Database

    from supagent.knowledge.learn_indices import prefer_dataset_time

    jobs = db.session.query(Database).filter(Database.database_name == "jobs").one()
    fstats = {"DELIVERED_TIME": {"type": "date", "min": "2026-08-28", "max": "2026-09-24"},
              "SHIPPED_TIME": {"type": "date", "min": "2026-08-27", "max": "2026-09-25"}, "CARRIER": {"type": "keyword"}}
    info = {"time_field": "DELIVERED_TIME", "time_range": ["2026-08-28", "2026-09-24"]}
    prefer_dataset_time(info, fstats, jobs.id, ("shipments",))
    assert info["time_field"] == "SHIPPED_TIME"                         # no dataset: the rule's choice (0.22.0: "delivered" is an end, not when the record happened)
    ds = SqlaTable(table_name="shipments", database_id=jobs.id, main_dttm_col="DELIVERED_TIME")
    db.session.add(ds)
    db.session.commit()
    try:
        prefer_dataset_time(info, fstats, jobs.id, ("shipments",))
        assert info == {"time_field": "DELIVERED_TIME", "time_range": ["2026-08-28", "2026-09-24"],
                        "time_field_from": "dataset"}
        from supagent.knowledge.learn_indices import dataset_time_now   # learned before: at once, not at the
        from supagent.knowledge.store import source_for, upsert            # next profile
        from supagent.models import Run

        src = source_for(jobs)
        run = db.session.query(Run).first()
        idx = upsert(run, src, "index", "", "shipments", {"stats": {"time_field": "SHIPPED_TIME",
                                                                     "time_range": ["2026-08-27", "2026-09-25"]}})
        made = [idx] + [upsert(run, src, "field", "shipments", n, {"data_type": st["type"], "stats": {
            k: v for k, v in st.items() if k != "type"}}) for n, st in fstats.items()]
        db.session.commit()
        assert dataset_time_now(idx, src, jobs.id, ("shipments",))
        assert (idx.stats["time_field"], idx.stats["time_range"]) == ("DELIVERED_TIME", ["2026-08-28", "2026-09-24"])
        assert not dataset_time_now(idx, src, jobs.id, ("shipments",))
        for o in made:
            db.session.delete(o)
        db.session.commit()
        ds.main_dttm_col = "CARRIER"                                     # not a date of the index: not taken
        db.session.commit()
        other = {"time_field": "DELIVERED_TIME"}
        prefer_dataset_time(other, fstats, jobs.id, ("shipments",))
        assert other == {"time_field": "SHIPPED_TIME", "time_range": ["2026-08-27", "2026-09-25"]}      # (the rule's choice again)
    finally:
        db.session.delete(ds)
        db.session.commit()


