"""More of the documentation readers: a Bitbucket Cloud repository read from one commit to the next (what changed only, a server busy for a
while, a file gone), a sign-in written wrong, and answers that are no page, no JSON or no text."""
from __future__ import annotations

import pytest

from test_docs_readers import HTML, SECRET, _doc, env, servers  # noqa: F401


@pytest.fixture()
def repo(env, servers, monkeypatch):  # noqa: F811
    """A Bitbucket Cloud repository of the test's own: its files by commit; `busy`: paths refused for now."""
    from supagent.knowledge import docs as D

    held = {"head": "c1", "files": {"c1": {"README.md": "# Shop\nThe shop.", "docs/run.md": "---\ntitle: Run it\ndescription: How to\n---\nRestart it.", "big.md": "x", "page.html": "<h1>Hi</h1><p>There</p>", "ops/backup": "no script"}},
            "changed": {}, "busy": set(), "no_diff": False, "main": "main", "huge": set(), "signed": True}
    root = "/2.0/repositories/acme/shop"

    def route(path, q, h):
        b = held["base"] + root
        rest = path[len(root):]
        if not held["signed"]:
            return 401, {}, {}
        if rest == "":
            return 200, {}, {"mainbranch": {"name": held["main"]} if held["main"] else None}
        if rest.startswith("/commits/"):
            return 200, {}, {"values": [{"hash": held["head"]}]}
        if rest.startswith("/diffstat/"):
            if held["no_diff"]:
                return 500, {}, "busy"
            return (200, {}, {"values": [{"new": {"path": p}, "old": {"path": p}} for p in held["changed"]], "next": f"{b}/diffstat/2?page=2"}) if q.get("page") != "2" and not rest.endswith("/2") else (200, {}, {"values": [None, {"old": {"path": "gone.md"}}]})
        if rest.startswith("/src"):
            parts = rest[len("/src"):].strip("/").split("/", 1)
            at = held["files"].get(parts[0] if parts[0] in held["files"] else held["head"], {})
            name = parts[1] if len(parts) > 1 else ""
            if name in at:
                if name in held["busy"]:
                    return 503, {}, "busy"
                return 200, {"Content-Type": "text/html" if name.endswith("html") else "text/plain"}, at[name]
            if name and not any(f.startswith(name.rstrip("/") + "/") for f in at):
                return 404, {}, "no"
            here = name.rstrip("/") + "/" if name else ""
            rows, seen = [None], set()
            for f in at:
                if not f.startswith(here):
                    continue
                tail = f[len(here):]
                if "/" in tail:
                    d = here + tail.split("/")[0]
                    if d not in seen:
                        seen.add(d)
                        rows.append({"type": "commit_directory", "path": d, "commit": {"hash": held["head"]}})
                else:
                    rows.append({"type": "commit_file", "path": f, "size": 10 ** 9 if f in held["huge"] else len(at[f]), "commit": {"hash": held["head"]}})
            return 200, {}, {"values": rows}
        return 404, {}, "no"

    api = servers(route)
    web = servers(lambda *a: (500, {}, "never asked"))
    held.update(base=api.base, api=api, web=web.base)
    monkeypatch.setattr(D, "CLOUD_APIS", {web.base.split("//", 1)[1]: api.base + "/2.0"})
    return held


def _titles(d):
    return [p["title"] for p in d.pages]


def test_a_cloud_repository_from_commit_to_commit(repo):
    from supagent.knowledge import docs as D

    repo["huge"].add("big.md")
    d = _doc(f"{repo['web']}/acme/shop")
    out = D.refresh(d)
    assert out["status"] == "ok" and _titles(d)[0] == "Shop (README.md)" and "Run it (docs/run.md)" in _titles(d) and "How to" in d.content and "There" in d.content and "big.md" not in d.content, (out, _titles(d))
    n = len(repo["api"].got)
    D.refresh(d)
    assert not any("/src" in r["path"] for r in repo["api"].got[n:])                               # the same commit: nothing read again
    repo["files"]["c2"] = {**repo["files"]["c1"], "docs/run.md": "Restart it twice.", "docs/new.md": "New."}
    repo["files"]["c2"].pop("page.html")
    repo.update(head="c2", changed={"docs/run.md": 1, "docs/new.md": 1, "page.html": 1}, busy={"docs/run.md"})
    n = len(repo["api"].got)
    D.refresh(d)
    read = {r["path"].split("/src/c2/")[-1] for r in repo["api"].got[n:] if "/src/c2/" in r["path"]}
    assert "README.md" not in read and "New." in d.content and "Restart it." in d.content and "There" not in d.content, (read, d.content)      # busy: the version read before stays
    repo["busy"] = set()
    D.refresh(d)
    assert "twice" in d.content                                                                     # and it is read again next time


def test_a_cloud_repository_that_does_not_say_what_changed(repo):
    from supagent.knowledge import docs as D

    d = _doc(f"{repo['web']}/acme/shop/src/main/")
    D.refresh(d)
    repo["files"]["c2"] = {"README.md": "# Shop\nChanged.", "docs/run.md": "Same."}
    repo.update(head="c2", no_diff=True, busy={"docs/run.md"})
    D.refresh(d)
    assert "Changed." in d.content and "Restart it." in d.content                                   # read in full; the busy file as it was
    repo["signed"] = False
    D.refresh(d)
    assert d.status == "error" and "asked to sign in" in d.error and "Changed." in d.content
    repo.update(signed=True, main=None, busy=set())
    e = _doc(f"{repo['web']}/acme/shop")
    assert D.refresh(e)["status"] == "ok"                                                           # no main branch said: as listed
    repo["files"]["c3"] = {"logo.png": "x"}
    repo["head"] = "c3"
    f = _doc(f"{repo['web']}/acme/shop/src/main/")
    d.enabled = e.enabled = False
    assert D.refresh(f)["status"] == "error" and "no text" in f.error, f.error


def test_one_file_of_a_cloud_repository_and_where_a_file_is(repo):
    from supagent.knowledge import docs as D

    d = _doc(f"{repo['web']}/acme/shop/src/main/docs/run.md")
    assert D.refresh(d)["status"] == "ok" and len(d.pages) == 1 and "Restart it." in d.content
    t = D.bitbucket_target(f"{repo['web']}/acme/shop")
    assert D._file_at(t, "a b.md", None)["raw"].endswith("/HEAD/a%20b.md") and D._file_at(t, "a.md", "c1")["raw"].endswith("/c1/a.md")
    assert D.bitbucket_target("ftp://x/y") is None and D.bitbucket_target(f"{repo['web']}/") is None


def test_the_requests_run_out(repo, monkeypatch):
    from supagent.knowledge import docs as D

    repo["files"]["c1"] = {f"docs/p{i}.md": f"Page {i}." for i in range(12)}
    d = _doc(f"{repo['web']}/acme/shop/src/main/", max_pages=20)
    monkeypatch.setattr(D, "_Calls", lambda n, C=D._Calls: C(5))
    out = D.refresh(d)
    assert out["status"] == "ok" and 0 < len(d.pages) < 12, out
    monkeypatch.undo()


def test_a_sign_in_written_wrong(env):  # noqa: F811
    from supagent.knowledge import docs as D
    from supagent.models import Doc

    d = Doc(kind="url", url="https://wiki.example.com/x")
    for body, why in (({"auth": {"type": "odd"}}, "sign-in: none, bearer"), ({"auth": {"type": "basic"}}, "write the user"), ({"auth": {"type": "header", "header": "a b"}}, "write the header's name"), ({"auth": "x"}, "auth: an object"),
                      ({"reader": "odd"}, "reader: web"), ({"files": "odd"}, "files: docs"), ({"ca_bundle": "/no/such.pem"}, "is not on this server")):
        with pytest.raises(D.DocError, match=why):
            D.configure(d, body)
    D.configure(d, {"auth": {"type": "header", "header": "X-Api-Key"}, "secret": SECRET, "verify_tls": "false", "ca_bundle": "", "files": "code"})
    assert D.sign_in(d).headers == {"X-Api-Key": SECRET} and D.describe_auth(d)["header"] == "X-Api-Key" and D.describe_auth(d)["verify_tls"] is False and SECRET not in str(D.describe_auth(d))
    D.configure(d, {"auth": {"type": "basic", "user": "bob"}, "secret": SECRET, "verify_tls": None, "files": "docs"})
    assert D.sign_in(d).headers["Authorization"].startswith("Basic ") and D.describe_auth(d)["user"] == "bob"
    D.configure(d, {"auth": {"type": "none"}})
    assert D.sign_in(d) is None and d.secret is None and D.describe_auth(d)["type"] is None
    for auth, secret, why in (({"type": "odd"}, "x", "unknown sign-in type"), ({"type": "bearer"}, "", "no token or password"), ({"type": "header", "header": "a b"}, "x", "header name is not valid")):
        with pytest.raises(D.DocError, match=why):
            D.sign_in(Doc(kind="url", url="https://x.example.com", auth=auth, secret=secret))
    assert D.describe_auth(Doc(auth={"type": "none"}))["type"] is None


def test_answers_that_are_no_page(env, servers):  # noqa: F811
    from supagent.knowledge import docs as D

    said = {"a": (200, {"Content-Type": "image/png"}, b"x")}
    s = servers(lambda path, q, h: said["a"])
    with pytest.raises(D.DocError, match="is not text"):
        D.fetch(s.base + "/x")
    for answer, why in (((200, {}, "<html>"), "JSON expected"), ((200, {}, "[1]"), "not an answer of the"), ((500, {}, "x"), "HTTP 500"), ((302, {"Location": "/x"}, ""), "too many redirects")):
        said["a"] = answer
        with pytest.raises(D.DocError, match=why):
            D._json(s.base + "/x", None, "Confluence")
    said["a"] = (200, HTML, "")
    d = _doc(s.base + "/empty")
    assert D.refresh(d)["status"] == "error" and "no text to read" in d.error
    said["a"] = (200, {"Content-Type": "text/html; charset=no-such"}, "<html><body><p>Caf\u00e9 noir and more text here</p></body></html>".encode("cp1252"))
    assert "Caf\u00e9" in D.fetch(s.base + "/old")[1]
    for url in ("ftp://x/y", "http://no-such-host.invalid/x"):
        with pytest.raises(D.DocError):
            D.fetch(url)
    assert D.origin("http://x:99999/") is None and D.origin("mailto:x") is None and D.origin("https://X.example.com/a") == ("https", "x.example.com", 443)


@pytest.mark.parametrize("url", ["ftp://wiki/x", "https://wiki.example.com/", "nothing"])
def test_addresses_that_are_not_confluences(ctx, url):
    from supagent.knowledge import docs as D

    assert D.confluence_target(url) is None
