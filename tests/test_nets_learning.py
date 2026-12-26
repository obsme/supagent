"""The learning and the backups, each of their safety nets failing once (tests/nets.py)."""
from __future__ import annotations

from nets import Nets
from test_learning_whole import full, learn, llm  # noqa: F401
from test_light_mode import _set
from test_platform_learned import patch  # noqa: F401
from test_platform_learned import platform  # noqa: F401


def _said(lost):
    return "\n".join(f"{a}\n    {b}" for a, b in lost)


def test_a_whole_learning(full, llm):  # noqa: F811
    def run():
        out, _steps, row = learn()
        if out["status"] not in ("done", "partial", "error", "stopped") or not row.finished_at:
            raise AssertionError(out["status"])

    with Nets() as n:
        lost = n.trip(run, 9)
    out, _s, row = learn()
    assert out["status"] in ("done", "partial") and not row.error
    assert len(n.done) > 40 and not lost, _said(lost)


def test_a_backup_and_its_return(full, llm, tmp_path):  # noqa: F811
    from supagent.knowledge import backup

    learn()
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
