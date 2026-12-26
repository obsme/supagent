"""(0.10.11) The Settings page's "Test the connection" of Grafana (its MCP server) and OpenSearch Dashboards: what
answers, what is wrong when not, never an exception. Invented names only."""
from __future__ import annotations

from supagent import osd as O


def test_osd_check(monkeypatch):
    conf = {"osd.url": "http://osd.invalid:5601", "osd.tenant": "global"}
    monkeypatch.setattr(O, "_setting", lambda k, d=None: conf.get(k, d))
    monkeypatch.setattr(O, "_get", lambda path, params: {"total": 7, "saved_objects": [{"id": "a"}]})
    out = O.check()
    assert out == {"ok": True, "said": "OpenSearch Dashboards answers: 7 dashboards in the tenant global"}

    def refused(path, params):
        raise O.OSDError("OpenSearch Dashboards refused the sign-in (401)")
    monkeypatch.setattr(O, "_get", refused)
    assert O.check() == {"ok": False, "said": "OpenSearch Dashboards refused the sign-in (401)"}
