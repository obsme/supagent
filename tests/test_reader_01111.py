"""(0.11.1) The reader of documents and repositories on what a team writes at scale: a heading, a front matter's key,
a secret's value or a scrape target followed by a long run of spaces read in linear time (the patterns backtracked
over the run: a minute for one line of 100,000 spaces), the same names and headings read as before."""
from __future__ import annotations

import time


def test_an_inventory_of_ten_thousand_hosts_is_read_in_linear_time_with_each_hosts_line(ctx):
    from supagent.knowledge.projects import _yaml_inventory

    text = ("all:\n  children:\n    web:\n      hosts:\n" + "".join(f"        web-{i:05d}:\n" for i in range(5000))
            + "    db:\n      hosts:\n"
            + "".join(f"        db-{i:05d}:\n          ansible_host: 10.0.{i // 250}.{i % 250}\n" for i in range(5000))
            + "    ranged:\n      hosts:\n        \"app-[01:03]\":\n        'one-off':\n")
    t0 = time.time()
    inv = _yaml_inventory("inventories/prod/hosts.yml", text)
    assert time.time() - t0 < 4                                     # (it took 8 s, a minute at 20,000)
    assert len(inv.all_hosts()) == 10004
    assert (inv.groups["web"]["line"], inv.groups["db"]["line"]) == (3, 5005)
    assert inv.groups["web"]["hosts"]["web-04999"] == 5004 and inv.groups["db"]["hosts"]["db-00001"] == 5009
    assert inv.groups["ranged"]["hosts"] == {"app-01": 15009, "app-02": 15009, "app-03": 15009, "one-off": 15010}


