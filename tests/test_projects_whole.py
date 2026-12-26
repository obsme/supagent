"""More of what a repository states: inventories written every way, plays whose hosts come from variables, a generic role deploying the
service its variables name, compose files, Helm and Terraform; settings files that look like inventories and are none."""
from __future__ import annotations




def test_what_is_no_inventory(ctx):
    from supagent.knowledge import projects as P

    assert P._ini_inventory("a", "[a]\nkey = value\n") is None and P._ini_inventory("a", "[[a]]\nx\n") is None and P._yaml_inventory("a.yml", "- a\n") is None and P._yaml_inventory("a.yml", "a: 1\n") is None
    inv = P._ini_inventory("hosts", "[web]\napp-[a:c].shop port=1\nnode-[01:03]\nweird-[x\n\n[both:children]\nweb\nboth\n") if P.HOST_TOKEN.match("weird-[x") else P._ini_inventory("hosts", "[web]\napp-[a:c].shop port=1\nnode-[01:03]\n\n[both:children]\nweb\nboth\n")
    assert {"app-a.shop", "app-c.shop", "node-01", "node-03"} <= set(inv.all_hosts()) and set(inv.hosts_of("both")) == set(inv.all_hosts())        # a group that holds itself: read once


