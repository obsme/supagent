"""(0.10.5) A second learning over the map the first made, every proposal approved and no document changed, proposes
nothing and removes nothing: the servers a person approved stay servers (no page's subject, no part, no group renamed
"(group)"), a table's "Target Group" says where a role runs (its "all": every server, no value), a server named after
its service hides no part's name, "(... on host)" reads the hosts in its brackets only, both ways stated is no link
reversed, a commented target is scraped by no one, a diagram's "Services" box is no part, and a playbook written as
a stream of YAML documents is read. A learned link whose words are still in a document is never proposed for removal
(the reading moved, not the documents); once the document drops them, its removal is proposed."""

from __future__ import annotations



def _repo(files, name="zqops"):
    from superset.extensions import db

    from supagent.models import Doc

    content, pages, at = [], [], 0
    for path, text in files.items():
        block = f"# {path}\n{text}"
        if content:
            at += 2
        pages.append({"url": f"https://git.example.com/projects/P/repos/{name}/browse/{path}", "title": path,
                      "chars": len(block), "at": at, "path": path, "commit": "c1"})
        content.append(block)
        at += len(block)
    d = Doc(kind="url", url=f"https://git.example.com/projects/P/repos/{name}/browse", status="ok", enabled=True,
            content="\n\n".join(content), pages=pages)
    db.session.add(d)
    db.session.commit()
    return d


def test_a_stream_of_yaml_documents_is_read(ctx):
    from supagent.knowledge.projects import _yaml

    assert _yaml("---\n# the playbook\n---\n- hosts: web\n  roles: [nginx]\n") == [{"hosts": "web", "roles": ["nginx"]}]
    assert _yaml("- hosts: a\n  roles: [x]\n---\n- hosts: b\n  roles: [y]\n") == [{"hosts": "a", "roles": ["x"]},
                                                                                  {"hosts": "b", "roles": ["y"]}]
    assert _yaml("a: 1\n") == {"a": 1} and _yaml("# nothing\n") is None and _yaml("a: [") is None


