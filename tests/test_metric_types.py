"""0.9.5: when no metadata gives a metric's type, its samples of the last day say what the name cannot: a count
without "_total" only increases (its value is a total since a restart, not the number asked); a "_count" that goes
down as well as up is a level (the connections now), not a count."""

from __future__ import annotations

from test_knowledge import world  # noqa: F401  (the fixture)


def test_the_samples_say_a_count_or_a_level(world):  # noqa: F811
    from supagent.knowledge.learn_metrics import _stat_query, data_says, probes_type

    assert data_says("nginx_ingress_controller_requests", "gauge", 2793.0, 0.0) == {"increases_only": 2793}
    assert data_says("pg_stat_activity_count", "summary", 2112.0, 1089.0) == {"goes_down": 1089, "changes": 2112}
    assert data_says("node_load1", "gauge", 7129.0, 3569.0) is None                    # a gauge: as it is
    assert data_says("jvm_gc_pause_seconds_count", "summary", 1438.0, 0.0) is None      # it counts: as it is
    assert data_says("ifOperStatus", "gauge", 4.0, 0.0) is None                         # too few changes
    assert data_says("pg_database_size_bytes", "gauge", 900.0, 0.0) is None             # a size: never asked
    assert not probes_type("pg_database_size_bytes", "gauge") and not probes_type("checkout_orders_total", "counter")
    # asked with its statistics (one request per metric, as before)
    q = _stat_query('{__name__="ifHCInOctets"}', "gauge", "ifHCInOctets", "24h", probe=True)
    assert 'sum(changes({__name__="ifHCInOctets"}[24h]))' in q and 'sum(resets({__name__="ifHCInOctets"}[24h]))' in q
    assert "min_over_time" in q and "changes" not in _stat_query('{__name__="x"}', "gauge", "x", "24h")


def test_a_lone_count_is_not_a_family_part():
    """pg_stat_activity_count has no _sum nor _bucket: its type is asked of its samples (the name itself was taken
    for its sibling)."""
    from supagent.knowledge.learn_metrics import family_part

    names = {"pg_stat_activity_count", "jvm_gc_pause_seconds_count", "jvm_gc_pause_seconds_sum",
             "http_server_request_duration_seconds_bucket", "http_server_request_duration_seconds_count"}
    assert not family_part("pg_stat_activity_count", names)
    assert family_part("jvm_gc_pause_seconds_count", names) and family_part("jvm_gc_pause_seconds_sum", names)
    assert family_part("http_server_request_duration_seconds_count", names)
    assert not family_part("node_load1", names)


