"""A platform whose servers are written with their domain in the metrics and without it in the logs."""
from __future__ import annotations

from test_platform_learned import ask, grafana, kibana, learn, logs, patch, platform, wave  # noqa: F401


def test_servers_written_with_their_domain(platform, monkeypatch):  # noqa: F811
    """`instance = "srv-3.example.com:9100"` in the metrics, `host = srv-3` in the logs: one server, however it is asked."""
    from supagent.light import entities as E
    from supagent.light import same

    hosts = [f"srv-{i}.example.com:9100" for i in range(1, 41)]
    p = platform(metrics={"node_load1": {"type": "gauge", "series": [{"instance": h, "job": "node"} for h in hosts], "at": wave}}, indices=logs())
    grafana(p, monkeypatch)
    kibana(monkeypatch)
    learn()
    kind = E.atlas(True).kinds["servers"]
    assert kind.total == 40 and {h.name: h.proof.level for h in kind.holders} == {"instance": "sure", "host": "sure"}
    for q in ("analyse Load of the servers on srv-3", "analyse Load of the servers on srv-3.example.com"):
        answer, _t = ask(q)
        assert "srv-3" in answer and "srv-4" not in answer and "srv-30" not in answer, answer
    answer, _t = ask("What is wrong with srv-3?")
    assert "Load of the servers" in answer and "Logs of the shop" in answer, answer
    assert same.matcher("instance", "srv-3", None) == 'instance=~"(?i)srv\\\\-3([.][a-z0-9.-]+)?(:[0-9]+)?"'
    assert same.matcher("instance", "srv-3", hosts[2]) == 'instance=~"srv\\\\-3\\\\.example\\\\.com(:[0-9]+)?"'
