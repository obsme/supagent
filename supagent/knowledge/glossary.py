"""The team's words (the catalog's glossary), term by term. The terms of a question are found
without the LLM and given with it in full, before where the data is: the words of a term (all of
them, or its rare word), a code its definition uses (D-1, W-4, UAT...), and the terms that a found
term names or that name it. Each term is also its own piece of the knowledge search."""

from __future__ import annotations

import re
from typing import Any


def slug(term: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(term).lower()).strip("-")[:60] or "term"


def entry_terms(entry: Any) -> list[tuple[str, str, str]]:
    """(ref, term, definition) of a glossary entry ([] when its YAML is not a mapping)."""
    from supagent.knowledge.catalog import CatalogError, parse_entry

    try:
        data = parse_entry("glossary", entry.fmt or "yaml", entry.content or "")
    except CatalogError:
        return []
    if not isinstance(data, dict):
        return []
    out, seen = [], set()
    for term, definition in data.items():
        if definition is None or not str(term).strip():
            continue
        key = slug(str(term))
        while key in seen:
            key += "-"
        seen.add(key)
        text = definition if isinstance(definition, str) else _flat(definition)
        out.append((f"entry:{entry.id}#{key}", str(term).strip(), " ".join(str(text).split())))
    return out


def _flat(value: Any) -> str:
    if isinstance(value, dict):
        return "; ".join(f"{k}: {_flat(v)}" for k, v in value.items())
    if isinstance(value, list):
        return ", ".join(_flat(v) for v in value)
    return str(value)


