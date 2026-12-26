"""(0.10.10) Alert rules for Grafana are never written by the agent: a draft is checked (the folder, group, fixed labels
and datasource of the settings only, labels of the allowed keys, metrics the datasource has, a number, a bounded
"for"), stored for an admin, created only on approval with grafana.writes on and its spec unchanged, then read back.
A second draft of the same rule finds the first. Invented names only."""
from __future__ import annotations

import pytest

from supagent import grafana as G


def test_the_caller_waits_the_timeout_at_most():
    import asyncio
    import time

    t0 = time.time()
    with pytest.raises(Exception):
        G._run(asyncio.sleep(5), 0.5)
    assert time.time() - t0 < 2


