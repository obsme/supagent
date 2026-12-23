"""Every page of the interface that is read (each GET address without a number in it), each safety net failing once: the same
answer as before, never a server error."""
from __future__ import annotations

import pytest

from conftest import login
from nets import Nets
from test_learning_whole import full, learn, llm  # noqa: F401
from test_platform_learned import patch, platform  # noqa: F401

WORDS = {"/supagent/api/search": "q=checkout+errors", "/supagent/api/item": "ref=metric:http_requests_total", "/supagent/api/chats/search": "q=checkout", "/supagent/dictionary/api/objects": "q=node&show=undescribed",
         "/supagent/dictionary/api/where_data": "q=checkout", "/supagent/dictionary/api/map/links": "id=1", "/supagent/admin/api/facets": "q=che", "/supagent/admin/api/usage": "days=7"}


@pytest.fixture()
def client(full, llm, app):  # noqa: F811
    from flask import g

    learn(False)
    for key in ("_login_user", "user"):
        if hasattr(g, key):
            delattr(g, key)
    c = app.test_client()
    login(c, "admin")
    return c


def test_every_page_read(client, app):
    paths = sorted({r.rule for r in app.url_map.iter_rules() if r.rule.startswith("/supagent") and "GET" in r.methods and "<" not in r.rule and "/static/" not in r.rule and "/mcp" not in r.rule})
    urls = [p + ("?" + WORDS[p] if p in WORDS else "") for p in paths]
    first = {u: client.get(u).status_code for u in urls}
    assert len(urls) > 50 and max(first.values()) < 500, {u: s for u, s in first.items() if s >= 500}

    def run():
        bad = {}
        for u in urls:
            r = client.get(u)
            if r.status_code >= 500 and "on purpose" not in r.get_data(as_text=True)[:2000]:
                bad[u] = (r.status_code, r.get_data(as_text=True)[:200])
            elif r.status_code >= 500:
                bad[u] = r.get_data(as_text=True)[:400]
        if bad:
            raise AssertionError(str(bad)[:1500])

    with Nets() as n:
        lost = n.trip(run, 6)
    assert len(n.done) > 60 and not lost, "\n".join(f"{a}\n    {b}" for a, b in lost)
