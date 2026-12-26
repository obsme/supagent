"""The agent writes catalog entries only on evidence it can check, marks them, takes them back
when the evidence breaks, and never touches what a person changed or deleted."""

from __future__ import annotations


from test_search import clean_knowledge  # noqa: F401
from test_knowledge import world  # noqa: F401


def test_a_persons_term_wins_over_the_agents(clean_knowledge):
    from supagent.knowledge.catalog import AGENT, conflicts, invalidate, load_catalog, save_entry

    save_entry({"title": "Ops terms", "classification": "glossary", "content": "MTTR: time to repair (people)"},
               by="admin")
    save_entry({"title": "Glossary from runbook", "classification": "glossary",
                "content": "MTTR: something else (agent)\nSLO: the objective (agent)"}, by=AGENT, origin="doc:1",
               evidence={"source": "document"})                       # newer, yet the person's term is kept
    invalidate()
    glossary = load_catalog()["glossary"]
    assert glossary["MTTR"] == "time to repair (people)" and glossary["SLO"] == "the objective (agent)"
    assert conflicts()["conflicts"][0]["kept"] == "Ops terms"


