"""compare_to_usual: is a metric unusual for this time (the same window on earlier weeks, median
and median absolute deviation, per series); offered only when a question asks for it."""

from __future__ import annotations

import datetime as dt
import types

import pytest



@pytest.mark.parametrize("now, before, verdict", [
    (30.0, [10.0, 11.0, 9.0, 10.0], "high"),
    (10.5, [10.0, 11.0, 9.0, 10.0], "normal"),
    (2.0, [10.0, 11.0, 9.0, 10.0], "low"),
    (10.2, [10.0, 10.0, 10.0, 10.0], "normal"),          # a flat series barely moving is not unusual
    (30.0, [10.0, 11.0], "unknown"),                     # not enough history
    (None, [10.0, 11.0, 9.0], "unknown"),
])
def test_the_verdict_of_one_series(now, before, verdict):
    from supagent.sources import _usual

    assert _usual(now, before)["verdict"] == verdict


class _Series:
    def __init__(self, labels: dict, value: float) -> None:
        self.labels = {"__name__": "cpu", **labels}
        self.points = [(1, value), (2, value), (3, float("nan"))]


class _Conn:
    zone = types.SimpleNamespace(utc_ms=lambda d: int(d.replace(tzinfo=dt.timezone.utc).timestamp() * 1000),
                                 local=lambda ms: dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).replace(tzinfo=None))
    week = 7 * 86_400_000

    def __init__(self) -> None:
        self.calls = []
        self.client = types.SimpleNamespace(query_range=self.query_range)

    def query_range(self, expr, start, end, step):
        k = round((_Conn.start - start) / self.week)
        self.calls.append(k)
        if k == 0:
            return [_Series({"node": "srv-1"}, 95.0), _Series({"node": "srv-2"}, 41.0)]
        if k > 12:                                  # the metrics are kept twelve weeks
            return []
        return [_Series({"node": "srv-1"}, 40.0 + k), _Series({"node": "srv-2"}, 40.0 + k)]

    def close(self):
        pass


_Conn.start = _Conn.zone.utc_ms(dt.datetime(2026, 9, 24, 2, 0))


