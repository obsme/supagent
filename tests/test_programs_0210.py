"""What a program is given, status by status: the text and the data say the same thing, and nothing that the text needs is missing from the data."""
from __future__ import annotations

import datetime as dt

import pytest

from tests.test_answers_0190 import FAILED, quiet
from tests.test_asking_0150 import DAY, data, form  # noqa: F401
from tests.test_light_mode import NOW, Talk, light  # noqa: F401

KEYS = {"status", "sources", "limited_to", "period", "rows", "notes", "not_read", "decided_by", "why", "llm_calls", "seconds"}


def asked(monkeypatch, q, *turns):
    from supagent import llm
    from supagent.light import api
    from supagent.security import acting_as

    monkeypatch.setattr(llm, "LLM", lambda *a, **k: Talk(*turns) if turns else quiet())
    with acting_as("admin"):
        got = api.ask("admin", q)
    return whole(got)


def whole(got):
    """What holds of every answer, whatever its status."""
    text, d = got["text"], got["data"]
    assert KEYS <= set(d), KEYS - set(d)
    end = text.rsplit("\n\nstatus: ", 1)[1].split("\n")
    assert end[0] == d["status"]
    for k in ("choices", "next"):
        assert [x for x in end if x.startswith(f"{k}: ")] == ([f"{k}: " + " | ".join(d[k])] if k in d else [])
        assert all(x and len(x) < 300 for x in d.get(k, ["x"])) and len(set(d.get(k, []))) == len(d.get(k, []))      # whole questions, each once
    if d["rows"]:
        assert d["status"] in ("answered", "partly") and d["sources"] and all(s["engine"] and s["name"] and s["calculates"] for s in d["sources"])
        assert dt.datetime.fromisoformat(d["period"]["from"]) < dt.datetime.fromisoformat(d["period"]["to"]) and d["period"]["said"] in text
        assert all(r["of"] and r["name"] and "value" in r and r["shown"] for r in d["rows"]) and any(r["shown"] in text for r in d["rows"])
        assert all(str(v).split(" ")[0].strip(",") in text for v in d["limited_to"].values())
    if d["status"] == "partly":
        assert d["notes"] and any(n.replace("**", "") in text.replace("**", "") for n in d["notes"])      # what is missing is said, in both
    if d["status"] == "unclear":
        assert 2 <= len(d["choices"]) <= 5 and not d["rows"]
    return text, d


def test_answered(data, monkeypatch):  # noqa: F811
    text, d = asked(monkeypatch, "how many failed parcel runs yesterday?", form(name="failed runs", **FAILED))
    assert d["status"] == "answered" and d["limited_to"] == {"STATUS": "FAILED"} and "not_limited_to" not in d and d["notes"] == [], d
    row, = d["rows"]
    assert row["shown"] in text and row["usual"] and "change_percent" in row


def test_the_conditions_are_those_that_were_applied(data, monkeypatch):  # noqa: F811
    _text, d = asked(monkeypatch, "failed runs of robot-3 yesterday", form(name="failed runs", **FAILED))
    assert d["limited_to"] == {"STATUS": "FAILED", "ROBOT": "robot-3"}, d
    _text, d = asked(monkeypatch, "failed runs of robot-1 and robot-2 yesterday", form(name="failed runs", source="S1", calculate="count", only=["STATUS=FAILED", "ROBOT=robot-1|robot-2"]))
    assert d["limited_to"]["STATUS"] == "FAILED" and set(d["limited_to"]) <= {"STATUS", "ROBOT"}, d


def test_partly(data, monkeypatch):  # noqa: F811
    _text, d = asked(monkeypatch, "average and maximum duration of the parcel runs yesterday", form(source="S1", calculate="average", field="DURATION_S"))
    assert d["status"] == "partly" and d["rows"][0]["unit"] == "s" and "maximum duration" in d["notes"][0], d
    assert d["rows"][0]["usual"] == 104.5 and d["rows"][0]["unusual"] is False, d      # several figures say what is usual as one does


@pytest.mark.parametrize("name, unit", [("db_query_duration_seconds_avg", "s"), ("app_latency_ms_p95", "ms"), ("http_request_duration_seconds_bucket", "s"), ("pool_size_max", None), ("sessions_value", None)])
def test_the_unit_is_in_the_name(ctx, name, unit):
    from supagent.light import measures

    assert measures.unit_of(name, None) == unit


@pytest.fixture()
def stops(data):  # noqa: F811
    """Two counters that say "stops", of which nobody wrote anything."""
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import KObject

    src = db.session.query(KObject.source_id).filter(KObject.name == "conveyor_stops_total", KObject.gone_at.is_(None)).order_by(KObject.id.desc()).first()[0]
    rows = [KObject(source_id=src, kind="metric", name=n, metric_type="counter", stats={"series": 2}) for n in ("press_halts_total", "oven_halts_total")]
    db.session.add_all(rows)
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    yield
    for r in rows:
        db.session.delete(r)
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)


def test_unclear_then_each_choice_is_clear(stops, monkeypatch):
    text, d = asked(monkeypatch, "how many halts yesterday?", form(source="S1", calculate="count"), form(source="S1", calculate="count"))
    assert d["status"] == "unclear" and {c.split(" in ")[-1].rstrip("?") for c in d["choices"]} == {"press_halts_total", "oven_halts_total"} and "halts" in text, (text, d)
    from supagent.light import finder, unclear

    for c in d["choices"]:                                    # asked as it is, by a program that remembers nothing: never the same question back
        name = c.split(" in ")[-1].rstrip("?")
        card = next(x for x in unclear_cards(name))
        assert unclear.sources(c, ["halt"], (1, [], {"agg": "count"}), card, unclear_cards(), {}) == (set(), []) and finder.index().by_name[name]


def unclear_cards(name=""):
    from supagent.light import asking

    return [asking.Card("S", "metric", n, x, 1) for n, x in enumerate(("press_halts_total", "oven_halts_total"), 1) if not name or x == name]


def test_no_data(data, monkeypatch):  # noqa: F811
    data.con.execute(f"DELETE FROM \"parcel-runs\" WHERE \"STARTED_AT\" >= TIMESTAMP '{NOW.date() - 3 * DAY}'")
    text, d = asked(monkeypatch, "average duration of the parcel runs today", form(source="S1", calculate="average", field="DURATION_S"))
    assert d["status"] == "no_data" and d["sources"] and d["not_read"] and text.lower().count("no data") == 1, (text, d)


def test_not_found(data, monkeypatch):  # noqa: F811
    text, d = asked(monkeypatch, "flux capacitor temperature")
    assert d["status"] == "not_found" and not d["rows"] and "flux capacitor" in text


def test_unavailable(data, monkeypatch):  # noqa: F811
    _text, d = asked(monkeypatch, "how many broken parcel runs by zone yesterday?", TimeoutError("30 s"), TimeoutError("30 s"))
    assert d["status"] == "unavailable" and not d["rows"]


def test_refused(data, monkeypatch):  # noqa: F811
    _text, d = asked(monkeypatch, "restart robot-3")
    assert d["status"] == "refused" and not d["rows"], d


def test_not_allowed(data, monkeypatch):  # noqa: F811
    from supagent.light import tries

    monkeypatch.setattr(tries, "closed_for", lambda *a: "You may not query the database that has it: **Prometheus**.")
    text, d = asked(monkeypatch, "cpu usage of robot-3 yesterday")
    assert d["status"] == "not_allowed" and "Prometheus" in text and not d["rows"], (text, d)


def test_is_it_up_is_not_allowed_either(data, monkeypatch):  # noqa: F811
    """Seen: "is srv-4 up?", by a person who may not query Prometheus: a dashboard on other servers said "nothing unusual", and srv-4 was down."""
    from supagent.light import agent as A
    from supagent.light import resources, tries

    said = []
    monkeypatch.setattr("supagent.light.hosts.is_server", lambda name: str(name).lower() in ("robot", "instance", "host", "node"))
    monkeypatch.setattr(resources, "find", lambda keys, where, sources, first=(), held=False: said.append((keys, dict(where), held)) or [])
    monkeypatch.setattr(tries, "closed_for", lambda a, keys, words: "**Servers that answer** is measured in Prometheus, which you may not query." if keys == ["down"] else "")
    from supagent.light import finder

    ix = finder.index()
    monkeypatch.setattr(ix, "sources", [*ix.sources, 99])
    text, d = asked(monkeypatch, "is robot-3 up?")
    assert d["status"] == "not_allowed" and "Prometheus" in text and not d["rows"], (text, d)
