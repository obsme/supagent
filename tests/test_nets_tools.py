"""The full agent's tools, each safety net of theirs failing once (tests/nets.py): a tool gives its result, or an error in words."""
from __future__ import annotations

import pytest

from nets import Nets
from test_learning_whole import full  # noqa: F401
from test_platform_learned import patch, platform  # noqa: F401
from test_tools_whole import DAY, T, browser, mail, world  # noqa: F401

LOGS = "logs-shop-*"


def _calls(w):
    m, d = w["metrics"], w["logs"]
    a, b = DAY
    return [
        lambda t: t.promql_query("sum by (app) (rate(http_requests_total[5m]))", "now-6h", "now", "5m", m), lambda t: t.promql_query('node_load1{instance="nowhere"}', database=m), lambda t: t.promql_query("http_requests_totals", database=m),
        lambda t: t.compare_to_usual("sum(rate(http_requests_total[5m]))", a, b, weeks=1, database=m), lambda t: t.compare_to_usual("node_load1", a, b, weeks=1, database=m),
        lambda t: t.compare_groups(LOGS, a, b, group_by=["app"], database=d, days=2), lambda t: t.compare_groups(LOGS, a, b, group_by=["app", "level"], measure="AVG(duration_ms)", database=d, days=2),
        lambda t: t.what_they_share(LOGS, a, b, focus="level = 'ERROR'", database=d), lambda t: t.compare_logs(LOGS, a, b, days=2, database=d), lambda t: t.compare_logs(LOGS, a, b, where="app = 'checkout'", days=2, database=d),
        lambda t: t.list_alerts(m), lambda t: t.check_health(a, b, database=m), lambda t: t.records_about("srv-1", a, b), lambda t: t.records_about("checkout", a, b), lambda t: t.system_links("checkout"),
        lambda t: t.describe_data("errors of checkout"), lambda t: t.describe_data(index="node_load1"), lambda t: t.search_knowledge("errors of checkout"), lambda t: t.data_changes(30), lambda t: t.search_my_chats("errors"),
        lambda t: t.chart_anomalies(), lambda t: t.list_reports(), lambda t: t.fix_chart_time_range(w["chart"]), lambda t: t.refresh_query_context(w["chart"]),
        lambda t: t.export_excel(f'SELECT app, COUNT(*) AS n FROM "{LOGS}" GROUP BY app', database=d), lambda t: t.chart_from_sql(f'SELECT app, COUNT(*) AS n FROM "{LOGS}" GROUP BY app', 'Logs', database=d),
        lambda t: t.send_email(["ops@example.com"], "Shop", "Hello"), lambda t: t.chart_image(chart_id=w["chart"]), lambda t: t.push_descriptions(), lambda t: t.push_metrics(),
        lambda t: t.add_note("Checkout is restarted on Mondays", title="Restart"), lambda t: t.search_notes("restarted"),
        lambda t: t.create_report(t.ReportRequest(name="Shop", dashboard_id=w["dash"], email_recipients=["ops@example.com"])),
    ]


def test_every_tool(T, world, mail, browser):  # noqa: F811
    from superset.extensions import db

    calls = _calls(world)

    def tried(f):
        try:
            return f(T)
        except (T.ToolError, TypeError) as ex:                  # said to the model in words ("tool error: ..."), as the agent does; a
            if isinstance(ex, TypeError) and "argument" in str(ex):        # wrong argument of this test is no tool's fault
                raise
            return {"error": str(ex)}

    wrong = {}
    for i, f in enumerate(calls):
        try:
            tried(f)
        except Exception as ex:  # pylint: disable=broad-except
            wrong[i] = f"{type(ex).__name__}: {str(ex)[:200]}"
            db.session.rollback()
    assert not wrong, wrong
    lost = []
    with Nets(only=("tools", "knowledge/", "grafana", "osd", "registry", "groupdiff", "grounding", "settings.py")) as n:
        for i, f in enumerate(calls):
            lost += [(f"call {i}: {a}", b) for a, b in n.trip(lambda f=f: tried(f), 6)]
            db.session.rollback()
    assert len(n.done) > 100 and not lost, "\n".join(f"{a}\n    {b}" for a, b in lost)
