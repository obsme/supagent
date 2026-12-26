"""docs/SETTINGS.md, written from supagent/settings.py: `python lab/make_settings_doc.py` in Superset's virtualenv (`--check`: only says whether it
is up to date). tests/test_docs.py runs the check."""
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
TITLES = {"light": "The chat", "map": "The Map", "reports": "Daily reports", "llm": "The LLM", "grafana": "Grafana", "osd": "Kibana / OpenSearch Dashboards",
          "agent": "Answers: where they run, what they may read", "usage": "LLM usage", "learn": "The daily learning", "knowledge": "Data dictionary", "roles": "Roles",
          "backup": "Backups", "search": "The search", "embed": "Search by meaning", "qdrant": "Qdrant", "rerank": "A reranker", "docs": "Wiki pages, repositories, documents",
          "mcp": "The MCP server inside Superset", "api": "The tools for other programs", "tools": "Files and e-mails", "chats": "The chats"}


def text():
    from supagent import settings

    groups = {}
    for spec in settings.SPECS:
        groups.setdefault(spec.key.split(".")[0], []).append(spec)
    out = ["# Every setting of supagent", "",
           f"{len(settings.SPECS)} settings. Most are never changed: the ones to set are on the Settings page, in the order of the user guide.", "",
           "On the page, or `superset supagent settings --set key=value`, or `SUPAGENT_<KEY>` in `superset_config.py` or in the environment (capitals, dots as underscores: `SUPAGENT_LLM_BASE_URL`).",
           "The page wins over the configuration, which wins over the environment. No restart is needed. This file is written by `lab/make_settings_doc.py`."]
    for group, specs in groups.items():
        out += ["", f"## {TITLES[group]}", "", "| Setting | Default | What it does |", "|---|---|---|"]
        for s in specs:
            default = "*(secret)*" if s.secret else "" if s.default in ("", None, [], {}) else "on" if s.default is True else "off" if s.default is False else ", ".join(map(str, s.default)) if isinstance(s.default, list) else str(s.default)
            said = re.sub(r"\s+", " ", re.sub(r"^\(\d[\d.]*\) ", "", s.help)).replace("|", "\\|")
            out.append(f"| `{s.key}` | {default.replace('|', chr(92) + '|')} | {said} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    path = os.path.join(HERE, "docs", "SETTINGS.md")
    new = text()
    old = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
    if "--check" in sys.argv:
        sys.exit("docs/SETTINGS.md is not up to date: python lab/make_settings_doc.py" if new != old else 0)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(new)
    print(path, len(new.splitlines()), "lines")
