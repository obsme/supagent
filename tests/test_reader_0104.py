"""(0.10.4) What a team writes, read better: a denied or past statement is no link, a clause after a colon or a
"which" has its own subject, arrows between parts, a table of hosts, a route ("through the proxy to the app server"),
where a part runs in another language; a monitoring configuration (scrape jobs, alertmanagers, data sources) in its
own files or in a deployment's variables; a Compose service's build folder speaks for it; a list's item stays one."""
from __future__ import annotations



def test_yaml_with_a_masked_secret_name_is_still_yaml(ctx):
    from supagent.knowledge.projects import _yaml

    data = _yaml("services:\n  db:\n    image: postgres\nsecrets:\n  ***:\n    file: ***\n")
    assert data["services"]["db"]["image"] == "postgres" and data["secrets"]["***"]["file"] == "***"


def test_a_pages_list_items_are_kept_apart(ctx):
    from supagent.knowledge.docs import html_to_text

    _title, text, _links = html_to_text("<ul><li>A → B</li><li>B → C</li></ul><p>The end.</p>")
    assert text.splitlines() == ["- A → B", "- B → C", "The end."]
