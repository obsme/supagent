"""The checks of an answer on their own, with what they must let pass: results that are not JSON, dates that do not exist, a mail sent without
its image, a chart never saved, a list cut, a text that goes round in circles."""
from __future__ import annotations

import json
import types

import pytest


@pytest.fixture()
def A(ctx):
    from supagent import agent

    return agent


def step(tool, result="{}", status="done", **args):
    return {"tool": tool, "called": tool, "status": status, "args": args, "result": result if isinstance(result, str) else json.dumps(result)}


def test_what_an_answer_says_was_done(A):
    mail = step("send_email", {"sent_to": ["a@b.example"], "images": 0, "attached": []})
    said = A.claims_check("The chart was sent by e-mail with the Excel file attached.", [mail, step("send_email", "broken")])
    assert "without an image" in said and "without an attachment" in said
    lab = "The query was saved in SQL Lab."
    assert "no query was saved in SQL Lab" in A.claims_check(lab, []) and not A.claims_check(lab, [step("save_sql_query")])
    assert A.action_claim(lab, [])[1] == "save_sql_query" and A.action_claim("The chart was saved in Superset.", [])[0] == "a chart was saved" and A.action_claim("All is well.", []) is None
    assert A.changed_chart([step("generate_chart", request={"save_chart": False}), step("execute_sql"), step("update_chart", '{"is_unsaved_state": true}')]) is False
    assert A.changed_chart([step("generate_chart", request={"save_chart": True})]) is True
    assert A._note_done([step("add_note", "not JSON"), step("add_note", {"saved": {"id": 1}})], "add_note", "saved") is True


def test_a_reply_to_a_check(A):
    draft, check, reply = {"role": "assistant", "content": "83 errors in checkout."}, {"role": "user", "content": "(Check"}, {"role": "assistant", "content": "It stands."}
    assert A.sent_back_draft([draft, check]) is None and A.sent_back_draft([draft, check, reply]) == "83 errors in checkout." and A.sent_back_draft([draft, {"role": "user", "content": "And?"}, reply]) is None
    given = [{"role": "tool", "content": "83 errors in checkout"}, draft, check, reply]
    assert A.argues_back("The answer stands as written.", "83 errors in checkout.", given) is True
    assert A.argues_back("The answer stands as written, but orders had 912 errors too.", "83 errors in checkout.", given) is False
    long = "Checkout wrote 83 errors between 08:00 and 09:00, most of them by the payment call. " * 4
    assert A.restore_earlier("See the answer above.", [{"role": "user", "content": "?"}, {"role": "assistant", "content": long}, {"role": "tool", "content": "x"}, reply], 0).startswith("Checkout wrote")
    assert A.restore_earlier("See the answer above.", [{"role": "assistant", "content": "Short."}, reply], 0) == "See the answer above." and A.restore_earlier("All well.", [], 0) == "All well."


def test_what_changed_and_when(A):
    rows = {"rows": ["not a row", {"id": "CHG-1041", "summary": "Payment 2.4"}, {"id": "CHG-1041", "summary": "again"}, {"note": "none"}]}
    q = "What changed on checkout this week?"
    sql = {"sql": 'SELECT * FROM changes-log'}
    trace = [step("search"), step("execute_sql", "broken", request=sql), step("execute_sql", {}, request={"sql": "SELECT 1"}), step("execute_sql", rows, request=sql)]
    assert A.changes_unsaid(q, "There were 12 port errors.", trace) == "CHG-1041 (Payment 2.4)" and A.changes_unsaid(q, "It was CHG-1041.", trace) is None
    ask = "Checkout returned errors on 2 October around 09:00. Find the root cause."
    late = "The cause is the release 2.4 deployed at 2026-10-01 18:00."
    assert A.latent_unexplained(ask, late, 2026)[2] == 15 and A.latent_unexplained(ask, "The release of 2026-13-45 18:00 is the cause.\nNothing else.", 2026) is None
    assert A.latent_unexplained("Errors on 31 February around 09:00, why?", late, 2026) is None and A.latent_unexplained(ask, late + " A promotion began at 09:00.", 2026) is None


def test_who_held_it(A):
    assert A._result_lines("a\nb") == ["a", "b"] and A._result_lines("[1]") == ["[1]"] and A._result_lines('{"rows": [{"a": 1, "b": "x"}, [2, "y"], 3]}') == ["1 x", "2 y"]
    assert A.waiter_named("Who held the lock?", "nobody", [step("execute_sql", status="error"), step("execute_sql", "x")]) is None


def test_figures_and_sizes(A):
    odd = [step("execute_sql", {"rows": [{"bytes": 5368709120}, {"bytes": "1.2.3"}, {"bytes": "9e999999"}]})]
    assert A.binary_misread("It is 0 GiB.", odd) is None and A.binary_misread("It is 5.37 GiB.", odd) and A.binary_misread("It is 5 GiB.", odd) is None
    assert 5368709120.0 in A._query_numbers(odd) and A._query_numbers([]) == set()
    no = "There is no data for checkout."
    assert A.zero_called_empty(no, [step("execute_sql", "broken")]) is None and A.zero_called_empty(no, [step("execute_sql", {"success": False})]) is None and A.zero_called_empty(no, [step("search")]) is None
    assert A.zero_called_empty(no, [step("execute_sql", {"success": True, "rows": [{"n": 0}]}), step("search")])[1] == "n"


def test_cut_and_repeating_texts(A):
    assert A.cut_short("") is False and A.cut_short("x", "length") is True and A.cut_short("| a | b") is True and A.cut_short("The metrics are in **Obs") is True and A.cut_short("All well.") is False
    block = "".join(f"Line {i}: I will now write the response, one final check of the figures and names.\n" for i in range(3))
    assert A.repeating("Start.\n" + block * 4) is not None and A.repeating(block) is None
    assert A.without_extrapolation("srv-01\nsrv-02", ["srv-01", "srv-02"])[0]


@pytest.fixture()
def charts(A, monkeypatch):
    said = {}
    a = types.SimpleNamespace(names=set(), question="Show the errors on 23 September", superset=types.SimpleNamespace(available=True, call=lambda tool, args: said.get(tool, "{}")))
    g = next(v for v in vars(A).values() if isinstance(v, type) and hasattr(v, "_dry_run"))
    c = g.__new__(g)
    c.agent, c.saved, c.dataset_of, c.parse = a, {}, {}, None
    c.said = said
    return c


def test_a_chart_before_and_after_it_is_saved(charts, monkeypatch):
    from supagent import tools

    assert charts._period_missing("x", {}) == [] and charts._period_missing(999999, {}) == []
    charts.said["get_chart_data"] = '{"data": "none"}'
    assert charts.shows(1) == ""
    charts.said["get_chart_data"] = "broken"
    assert charts.shows(1) == ""
    charts.said["generate_chart"] = "broken"
    assert charts._dry_run(1, {}) is None
    charts.said["generate_chart"] = '{"success": false, "error": "no such column"}'
    assert "no such column" in charts._dry_run(1, {})
    charts.said["generate_chart"] = '{"previews": {"table": {"row_count": 0}}}'
    assert "NO ROWS" in charts._dry_run(1, {})
    charts.agent.superset.available = False
    assert charts.after("generate_chart", {}, "broken") == "broken" and charts.after("execute_sql", {}, "x") == "x"
    monkeypatch.setattr(tools, "fix_chart_time_range", lambda i: {"time_range": "2026-09-23 : 2026-09-24"})
    monkeypatch.setattr(tools, "refresh_query_context", lambda i, keep_existing=False: 1 / 0)
    out = charts.after("generate_chart", {"request": {"dataset_id": 3}}, '{"chart": {"id": 9, "slice_name": "Errors"}}')
    assert "saved as the chart's time range" in out and charts.saved == {"Errors": 9} and charts.dataset_of == {9: 3}
    monkeypatch.setattr(tools, "fix_chart_time_range", lambda i: 1 / 0)
    assert "time range" not in charts.after("generate_chart", {"request": {}}, '{"chart": {"id": 9, "slice_name": "Errors"}}')

    def refused(config):
        raise ValueError("unknown chart type")

    charts.parse = refused
    _n, _a, said = charts.before("generate_chart", {"request": {"dataset_id": 3, "config": {"chart_type": "table", "sort_by": ["n desc"]}}})
    assert said and "unknown chart type" in said
    assert "cannot change the dataset" in charts.before("update_chart", {"request": {"identifier": 9, "dataset_id": 4}})[2]
