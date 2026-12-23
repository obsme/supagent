"""The full agent's learning, its Context pages, its backups and its map, each of their safety nets failing once (tests/nets.py)."""
from __future__ import annotations

import pytest

from nets import Nets
from test_learning_whole import ALL_ON, full, learn, llm, undescribed  # noqa: F401
from test_light_mode import _set
from test_platform_learned import patch, platform  # noqa: F401


def _said(lost):
    return "\n".join(f"{a}\n    {b}" for a, b in lost)


@pytest.mark.parametrize("llm_too", [False, True])
def test_a_whole_learning(full, llm, llm_too):  # noqa: F811
    llm("good")

    def run():
        undescribed()
        out, _steps, row = learn(llm_too)
        if out["status"] not in ("done", "partial", "error", "stopped") or not row.finished_at:
            raise AssertionError(out["status"])

    with Nets() as n:
        lost = n.trip(run, 9)
    out, _s, row = learn(False)
    assert out["status"] in ("done", "partial") and not row.error
    assert len(n.done) > 80 and not lost, _said(lost)


def test_the_later_steps_all_asked_for(full, llm):  # noqa: F811
    llm("good")
    _set(**ALL_ON)
    try:
        def run():
            out, _steps, row = learn(True)
            if out["status"] not in ("done", "partial", "error", "stopped") or not row.finished_at:
                raise AssertionError(out["status"])

        with Nets(skip=("knowledge/learn_", "knowledge/describe", "knowledge/context.py")) as n:
            lost = n.trip(run, 6)
    finally:
        _set(**dict.fromkeys(ALL_ON))
    assert len(n.done) > 60 and not lost, _said(lost)


def test_the_context_pages(full, llm):  # noqa: F811
    from supagent.knowledge import context

    llm("good")
    learn(False)

    def run():
        out = context.build_context(reason="test")
        if not isinstance(out, dict) or not out.get("status"):
            raise AssertionError(str(out)[:300])

    with Nets() as n:
        lost = n.trip(run, 9)
    assert len(n.done) > 25 and not lost, _said(lost)


def test_a_backup_and_its_return(full, llm, tmp_path):  # noqa: F811
    from supagent.knowledge import backup

    learn(False)
    _set(backup__dir=str(tmp_path))

    def run():
        out = backup.run_backup(reason="test")
        if out.get("status") not in ("done", "partial", "error"):
            raise AssertionError(str(out)[:300])
        backup.listing()

    try:
        with Nets() as n:
            lost = n.trip(run, 5)
        assert backup.run_backup(reason="test")["status"] == "done"
        assert len(n.done) > 3 and not lost, _said(lost)
    finally:
        _set(backup__dir=None)
