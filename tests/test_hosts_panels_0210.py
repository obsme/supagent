"""A full server name on the dashboards: the panels of OpenSearch Dashboards and the charts of Superset are limited to this server, however their records write it."""
from __future__ import annotations

import datetime as dt

import pytest
from test_panels_values import NOW, R, kibana  # noqa: F401   pylint: disable=unused-import
from test_superset_values import lab, read  # noqa: F401   pylint: disable=unused-import

COUNT = {"index": "jobs-*", "time": "ts", "parts": [{"metrics": [{"type": "count", "name": "documents"}], "buckets": []}]}


def records(names, days=36):
    out, t = [], NOW - dt.timedelta(days=days)
    while t < NOW:
        out += [{"ts": t.replace(tzinfo=dt.timezone.utc).isoformat(), "host": n} for n in names]
        t += dt.timedelta(hours=1)
    return out


@pytest.mark.parametrize("asked, want", [("srv-3", 72.0), ("SRV-3.CORP.EXAMPLE", 72.0), ("srv-3.corp.example:9100", 72.0), ("srv-33", 24.0), ("srv-3-db", 24.0), ("srv-4", 0.0)])
def test_a_panel_of_opensearch_dashboards(kibana, asked, want):  # noqa: F811
    r, _es = kibana(records(["srv-3", "SRV-3.corp.example", "srv-3.corp.example", "srv-33", "srv-3-db"]), COUNT, {"host": asked})
    assert (r.lines[0].value if r.lines else 0.0) == want, (r.status, r.reason)


def test_a_chart_of_superset(read, monkeypatch):  # noqa: F811
    from supagent.light import hosts

    monkeypatch.setattr(hosts, "is_server", lambda name: name == "app")      # (the table of this fixture has no server: its applications play them)
    for asked in ("pay", "PAY.corp.example", "pay.corp.example:9100"):
        r = read("runs", {"app": asked})
        assert [x.name for x in r.lines] == ["PAY"] and r.lines[0].value == 96.0, (asked, r.status, r.reason)
    r = read("failed", {"app": "pay.corp.example"})             # with a condition of the chart's own: both hold
    assert [(x.value, x.usual) for x in r.lines] == [(1.0, 1.0)]
    assert read("runs", {"app": "pa"}).status in ("empty", "quiet")
