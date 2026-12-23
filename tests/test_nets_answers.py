"""Each safety net a question goes through fails once (tests/nets.py): the question is answered, or says why not in words."""
from __future__ import annotations

import pytest

from nets import Nets
from test_broken_parts import QUESTION, ask, home  # noqa: F401
from test_learning_whole import full  # noqa: F401
from test_light_mode import _set
from test_platform_learned import patch, platform  # noqa: F401


def _flow(ask, question, chat=None):  # noqa: F811
    def run():
        m, _ = ask(question, chat)
        if m.status == "cancelled" and m.content == "(stopped)":              # the Stop button's own signal was the one tried
            return
        if m.status not in ("done", "error") or not (m.content or "").strip():
            raise AssertionError(f"{m.status}: {m.content!r}")
        if m.status == "error" and "on purpose" not in m.content:
            raise AssertionError(f"lost: {m.content}")

    return run


@pytest.mark.parametrize("pipeline", ["classic", "governed"])
def test_a_question(ask, pipeline):  # noqa: F811
    _set(agent__pipeline=pipeline)
    try:
        _, chat = ask()
        with Nets() as n:
            lost = n.trip(_flow(ask, QUESTION)) + n.trip(_flow(ask, "and for payment yesterday?", chat)) + n.trip(_flow(ask, "Which servers does checkout depend on, and what changed?"))
    finally:
        _set(agent__pipeline=None)
    assert len(n.done) > 60 and not lost, "\n".join(f"{a}\n    {b}" for a, b in lost)
