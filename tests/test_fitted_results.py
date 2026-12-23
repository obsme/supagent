"""A tool's result longer than the LLM's room for it: what repeats the conclusion goes first, the conclusion stays."""
from __future__ import annotations

import json

import pytest


def _comparison():
    rec = [{"at": f"2026-12-23 0{i}:00", "what": "x" * 200} for i in range(6)]
    return {"what_stands_out": ["errors of checkout: 5 times their usual"], "measures": [
        {"measure": f"m{k}", "also_on": ["y" * 100] * 5, "values": [{"value": "a", "now": 1, "then": [1, 2, 3] * 20}] * 4} for k in range(4)],
        "sql_outside_the_scope": "SELECT " + "z" * 900, "related": [{"table": "changes", "sql": "S" * 500, "latest": list(rec)}], "against": [{"group": "g", "what_differs": "d" * 3000}],
        "fields": {"app": {"groups": [{"v": "b" * 90}] * 20}}, "the_rows_there": {"related": [{"sql": "S" * 400, "latest": list(rec)}], "what_stands_out": ["t" * 900] * 5},
        "against_reference_days": ["r" * 200] * 6 + ["no data on Monday"], "stages": ["s" * 900] * 3, "note": "n" * 2000, "compared_with": "c" * 2000}


@pytest.mark.parametrize("room", [20000, 9000, 6000, 4000, 3000, 2000, 100])
def test_a_comparison_of_groups(ctx, room):
    from supagent.tools import _fitted

    whole = len(json.dumps(_comparison()))
    out = _fitted(_comparison(), room)
    size = len(json.dumps(out))
    assert out["what_stands_out"] == ["errors of checkout: 5 times their usual"] and size <= whole and (size <= room or room < 5000), (room, size)
    if room == 100:                                        # everything that can go went, and it is still a result
        assert len(out["measures"]) == 1 and "also_on" not in out["measures"][0] and len(out["note"]) == 300 and out["against_reference_days"][-1] == "no data on Monday" and len(out["stages"][0]) == 260
        assert len(out["related"][0]["latest"]) == 1 and len(out["fields"]["app"]["groups"]) == 4 and len(out["the_rows_there"]["what_stands_out"]) == 2


@pytest.mark.parametrize("room", [50000, 4000, 1500, 100])
def test_a_comparison_of_logs(ctx, room):
    from supagent.tools import _fitted_logs

    res = {"patterns": [{"pattern": f"p{i}", "verdict": "as usual" if i % 2 else "new", "wordings": ["w" * 90] * 4, "example": "e" * 300, "where": {"app": "a" * 50}} for i in range(12)]}
    out = _fitted_logs(json.loads(json.dumps(res)), room)
    assert out["patterns"] and out["patterns"][0]["verdict"] == "new"
    if room == 50000:
        assert out == res
    elif room == 100:
        assert len(out["patterns"]) == 4 and all(p["verdict"] == "new" and "example" not in p for p in out["patterns"])
    from supagent.tools import _fitted

    assert _fitted({"a": 1}) == {"a": 1} and _fitted_logs({}) == {}
