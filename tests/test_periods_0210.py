"""One period in every wording: the part of the sentence that says "during the day" adds nothing to a day that is named."""
from __future__ import annotations

import datetime as dt

import pytest

NOW = dt.datetime(2026, 9, 24, 23, 30)
DAY = dt.datetime(2026, 9, 24)


@pytest.mark.parametrize("q, start, end", [
    ("cpu during the day", DAY, NOW), ("cpu of srv-3 during the day yesterday", DAY - dt.timedelta(days=1), DAY), ("yesterday during the day", DAY - dt.timedelta(days=1), DAY),
    ("failed jobs over the day", DAY, NOW), ("failed jobs of the day", DAY, NOW), ("jobs per day during the week", dt.datetime(2026, 9, 21), NOW), ("errors during the week", dt.datetime(2026, 9, 21), NOW),
    ("errors during the morning", DAY + dt.timedelta(hours=5), DAY + dt.timedelta(hours=12)), ("errors in the morning yesterday", DAY - dt.timedelta(hours=19), DAY - dt.timedelta(hours=12)),
    ("les erreurs dans la journ\u00e9e d'hier", DAY - dt.timedelta(days=1), DAY), ("les jobs pendant la semaine", dt.datetime(2026, 9, 21), NOW)])
def test_the_same_period(ctx, q, start, end):
    from supagent.light import window as W

    w = W.read(q, NOW)
    assert w is not None and (w.start, w.end) == (start, end), w


@pytest.mark.parametrize("q", ["busiest hour of the day", "which day of the week has the most errors", "the end of the week batch"])
def test_no_period_is_said(ctx, q):
    from supagent.light import window as W

    assert W.read(q, NOW) is None
