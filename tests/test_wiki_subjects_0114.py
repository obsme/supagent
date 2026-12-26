"""(0.11.4) A wiki of thousands of pages on many subjects, summarized well (the user's request of 20 October 2026: the
summary of 6,000 wiki pages on many different subjects, every subject understood, and where pages disagree, the date
each was written compared and the most recent one followed). The readers keep the date a page's source says it was
last changed (Confluence: version.when; a web page: a dated meta, else its Last-Modified when older than the answer)
and a Confluence page's parents; a summary reads every branch of a wiki's tree (each subject its room, its own page
first, then its most linked and its latest pages), each page with its date; the writer follows the most recent
source and says what changed."""
from __future__ import annotations

from email.utils import formatdate

from test_docs_readers import HTML, SECRET, _doc, _html, env, servers  # noqa: F401  (the fixtures)


# --------------------------------------------------------------------------------------------- #
# the readers: a page's date, a Confluence page's parents
# --------------------------------------------------------------------------------------------- #
def test_a_day_is_what_the_source_says_or_none(app):
    from supagent.knowledge.docs import day_of

    assert day_of("2025-03-14T10:22:31.000+01:00") == "2025-03-14"          # Confluence's version.when
    assert day_of("2024-11-02") == "2024-11-02"
    assert day_of("Wed, 05 Feb 2025 10:00:00 GMT") == "2025-02-05"            # an HTTP date (Last-Modified)
    for wrong in (None, "", "yesterday", "2025-13-40", "1970-01-01T00:00:00Z", "2999-01-01", "20250314", "3.14"):
        assert day_of(wrong) is None, wrong                                    # not a date, or not a plausible one


def _space(when: dict, parents: dict):
    """A Confluence space OPS (Data Center, /confluence): 100 its home, 101 under it, 102 under 101; each page with the
    version.when of `when` (none: no date said) and the ancestors of `parents`."""
    titles = {"100": "Operations", "101": "Billing", "102": "Billing runbook"}

    def page(pid: str) -> dict:
        version = {"number": 4, **({"when": when[pid]} if when.get(pid) else {})}
        return {"id": pid, "type": "page", "title": titles[pid], "status": "current", "version": version,
                "space": {"key": "OPS"}, "ancestors": [{"id": a, "type": "page", "title": titles[a]} for a in parents[pid]],
                "body": {"storage": {"value": f"<p>The page {titles[pid]}.</p>", "representation": "storage"}},
                "_links": {"webui": f"/display/OPS/{titles[pid].replace(' ', '+')}"}}

    def route(path, q, h):
        if path == "/confluence/rest/api/content" and q.get("spaceKey") == "OPS":
            return 200, {}, {"results": [page(k) for k in titles], "start": 0, "limit": 25, "size": 3, "_links": {}}
        return 404, {}, {"statusCode": 404}

    return route


def test_a_confluence_page_keeps_when_it_was_changed_and_its_parents(env, servers, app):
    from test_dictionary_080 import _client

    from supagent.knowledge import docs as D

    s = servers(_space({"100": "2023-10-02T09:00:00.000Z", "101": "2026-03-12T17:45:00.000+01:00"},
                       {"100": [], "101": ["100"], "102": ["100", "101"]}))
    d = _doc(f"{s.base}/confluence/display/OPS", auth={"type": "bearer"}, secret=SECRET)
    assert D.refresh(d)["status"] == "ok"
    pages = {p["title"]: p for p in d.pages}
    assert pages["Operations"]["modified"] == "2023-10-02" and pages["Billing"]["modified"] == "2026-03-12"
    assert "modified" not in pages["Billing runbook"]                       # no date said: none kept, never guessed
    assert [pages[t]["ancestors"] for t in ("Operations", "Billing", "Billing runbook")] == [[], ["100"], ["100", "101"]]
    assert all("ancestors" in r["query"]["expand"].split(",") for r in s.got)           # asked with the pages
    with _client(app, "admin") as c:                                     # the document's pages list says the day
        got = c.get(f"/supagent/admin/api/docs/{d.id}/pages").get_json()["pages"]
    assert {p["title"]: p["modified"] for p in got} == {"Operations": "2023-10-02", "Billing": "2026-03-12",
                                                         "Billing runbook": None}


def test_a_web_page_says_its_date_by_its_meta_or_an_old_last_modified(env, servers):
    from supagent.knowledge import docs as D

    links = "".join(f"<a href='/docs/{x}'>{x}</a> " for x in ("old", "now", "ld", "none"))

    def site(path, q, h):
        if path == "/docs/":
            return 200, HTML, _html("Docs", '<meta property="article:modified_time" content="2024-11-02T08:00:00Z">'
                                            f"<p>Start.</p>{links}")
        if path == "/docs/old":           # a file served as it is: changed long before it was asked for
            return 200, {**HTML, "Last-Modified": "Wed, 05 Feb 2025 10:00:00 GMT"}, _html("Old", "<p>Old text.</p>")
        if path == "/docs/now":           # a page made for each request: its Last-Modified is now, not a change
            return 200, {**HTML, "Last-Modified": formatdate(usegmt=True)}, _html("Now", "<p>Made now.</p>")
        if path == "/docs/ld":            # its structured data says when it was changed
            return 200, HTML, _html("Ld", '<script type="application/ld+json">{"@type": "Article", '
                                          '"dateModified": "2026-01-20T12:00:00+00:00"}</script><p>Dated.</p>')
        if path == "/docs/none":
            return 200, HTML, _html("None", "<p>No date said.</p>")
        return 404, {}, "no"

    d = _doc(servers(site).base + "/docs/")
    assert D.refresh(d)["status"] == "ok"
    said = {p["title"]: p.get("modified") for p in d.pages}
    assert said == {"Docs": "2024-11-02", "Old": "2025-02-05", "Now": None, "Ld": "2026-01-20", "None": None}
    assert D.html_to_text(_html("T", "<p>x</p>")) == ("T", "x", [])          # its callers: three things, as before


# --------------------------------------------------------------------------------------------- #
# the summaries: every subject of a big wiki, each page dated, the latest change, what is archived last
# --------------------------------------------------------------------------------------------- #


