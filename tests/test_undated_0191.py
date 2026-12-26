"""0.19.1: an index whose records have no date (the list of the applications, of the teams) is read as it is now: "how many applications are there?" was "no value could be read"."""
import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import Talk, _ask, light  # noqa: F401


@pytest.fixture()
def undated(data):  # noqa: F811
    from superset.extensions import db

    from supagent.models import KObject

    ix = db.session.query(KObject).filter_by(kind="index", name="parcel-runs").one()
    ix.stats = {**ix.stats, "time_field": None}
    for f in db.session.query(KObject).filter_by(kind="field", parent="parcel-runs", name="STARTED_AT"):
        f.data_type = "keyword"
    db.session.commit()
    return data


@pytest.mark.parametrize("q, args, by, said", [
    ("how many robots are there?", {"field": "ROBOT", "calculate": "distinct"}, "", "Robots, in all: **3**."),
    ("how many robots in the north?", {"field": "ROBOT", "calculate": "distinct"}, "", "Robots (NORTH), in all: **1**."),
    ("robots by zone", {"field": "ROBOT", "calculate": "distinct"}, "ZONE", "| SOUTH | 2 |")])
def test_a_list_without_dates_is_read_as_it_is(undated, monkeypatch, q, args, by, said):
    text, _t, a = _ask(monkeypatch, q, Talk(form(source="S1", name="robots", by=by, **args)))
    assert said in text and "a list without dates, as it is now" in text and "24 hours" not in text and "history" not in text and "usually" not in text, text
    assert all("STARTED_AT" not in s for s in undated.asked if "COUNT" in s), undated.asked


def test_by_day_needs_a_date(undated, monkeypatch):
    text, _t, _a = _ask(monkeypatch, "robots by day", Talk(form(source="S1", name="robots", field="ROBOT", calculate="distinct", by="@day")))
    assert "no time field" in text or "no date" in text, text
