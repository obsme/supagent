"""What an answer leaves for the page: the files its tools wrote, the rows of its queries, a title for each, the last try only; and an
answer whose user is gone, stopped, or whose report cannot be closed."""
from __future__ import annotations

import datetime as dt
import json
import os

import pytest

from test_broken_parts import ask, home  # noqa: F401
from test_light_mode import _set


def _step(tool, full=None, **kw):
    return {"tool": tool, "called": tool, "status": "done", "seconds": 0, "args": {}, "full": full if isinstance(full, str) or full is None else json.dumps(full), "result": full if isinstance(full, str) or full is None else json.dumps(full), **kw}


def test_the_rows_of_the_queries(ctx):
    from supagent.runner import _results_of, queries_of

    prom = {"expr": "up", "database": "m", "database_id": 1, "start": "a", "end": "b", "series": [{"labels": {"app": "shop"}, "values": [["10:00", 1]]}, {"labels": {}, "values": [["10:00", 2]]}]}
    out = _results_of([_step("promql_query", prom, args={"expr": "up"}), _step("execute_sql", {"columns": ["a"], "rows": [[1]], "database": "l"}, args={"request": {"sql": "SELECT a FROM t"}}), _step("execute_sql", "{broken"), _step("execute_sql", {"error": "x"}),
                       _step("execute_sql", {"columns": []}), _step("search_notes", {"rows": []}), _step("execute_sql")])
    assert [r["tool"] for r in out] == ["promql_query", "execute_sql"] and out[0]["rows"] == [["10:00", "app=shop", 1], ["10:00", "up", 2]] and out[0]["start"] == "a"
    assert queries_of(out)[0]["rows"] == 2


@pytest.mark.parametrize("times,want", [([], ""), (["x"], ""), (["2026-12-23 10:00"], "23 Dec"), (["2026-12-23", "2026-12-24"], "23 Dec"), (["2026-12-20", "2026-12-24"], "20-23 Dec"), (["2026-11-30", "2026-12-02"], "30 Nov - 1 Dec"),
                                        (["2026-12-23 00:00", "2026-12-23 06:00"], "23 Dec 00:00-06:00"), (["2026-12-22 08:00", "2026-12-24 09:30"], "22 Dec 08:00 - 24 Dec 09:30")])
def test_a_window_in_words(ctx, times, want):
    from supagent.runner import _window

    assert _window(times) == want


def test_the_last_try_only(ctx):
    from supagent.runner import _sql_parts, latest_tries, name_results

    r = lambda sql, tool="execute_sql": {"tool": tool, "database_id": 1, "columns": ["n"], "rows": [[1]], "sql": sql}  # noqa: E731
    a, b, c = r("SELECT n FROM t WHERE env = 'PROD'"), r("SELECT n FROM t WHERE env = 'PROD' AND a <> 1"), r("SELECT n FROM t WHERE env = 'UAT'")
    kept = latest_tries([a, b, c])
    assert kept == [b, c]
    name_results(kept)
    assert "PROD" in kept[0]["title"] and "UAT" in kept[1]["title"]
    assert _sql_parts({"tool": "promql_query", "sql": 'sum(rate(http_requests_total{app="x"}[5m]))', "start": "a", "end": "b"}) == ({"http_requests_total"}, ['app="x"'], ["a", "b"]) and _sql_parts({"sql": "SELECT ("})[0] == set()


def test_the_files_of_an_answer(ctx, tmp_path):
    from superset.extensions import db

    from supagent import runner as R
    from supagent.models import Conversation, File, Message

    small, big = tmp_path / "small.xlsx", tmp_path / "big.csv"
    small.write_bytes(b"x")
    big.write_bytes(b"x" * (1024 * 1024 + 1))
    said = [_step("export_excel", {"path": str(p), "rows": 3, "truncated": False}) for p in (small, small, big, tmp_path / "gone")] + [_step("export_excel", "{broken"), _step("execute_sql", {"path": str(small)})]
    files = R._files_of(said)
    assert [os.path.basename(f["path"]) for f in files] == ["small.xlsx", "big.csv"]
    _set(tools__max_file_mb=1)
    try:
        c = Conversation(user_id=1, title="x")
        db.session.add(c)
        db.session.flush()
        m = Message(conversation_id=c.id, role="assistant", status="done", content="")
        db.session.add(m)
        db.session.commit()
        kept = R._keep_files(m.id, files)
    finally:
        _set(tools__max_file_mb=None)
    assert kept[0]["id"] and kept[0]["rows"] == 3 and "too big to keep here" in kept[1]["note"]
    db.session.query(File).filter_by(id=kept[0]["id"]).delete()
    db.session.query(Message).filter_by(id=m.id).delete()
    db.session.query(Conversation).filter_by(id=c.id).delete()
    db.session.commit()


def test_an_answer_whose_user_is_gone_and_one_already_taken(ctx):
    from superset.extensions import db

    from supagent import runner as R
    from supagent.models import Conversation, Message

    c = Conversation(user_id=999999, title="x")
    db.session.add(c)
    db.session.flush()
    m = Message(conversation_id=c.id, role="assistant", status="pending", content="")
    db.session.add(m)
    db.session.commit()
    mid = m.id
    assert R.run_answer(mid) is True and R.run_answer(mid) is False and R.run_answer(999999) is False
    db.session.expire_all()
    assert "no longer exists" in db.session.get(Message, mid).content and db.session.get(Message, mid).finished_at <= dt.datetime.utcnow()
    db.session.query(Message).filter_by(id=mid).delete()
    db.session.query(Conversation).filter_by(id=c.id).delete()
    db.session.commit()
