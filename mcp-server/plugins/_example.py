"""A tool of your own. Copy to plugins/<name>.py (a name without a first "_") and restart: it is listed with the others.

`config` is the whole config.toml: add your own [block] to it, with config.secret() for its passwords."""
from __future__ import annotations

from typing import Any


def register(server: Any, config: dict[str, Any]) -> None:
    sites = (config.get("server") or {}).get("sites") or ["north", "south"]

    @server.tool(annotations={"readOnlyHint": True})
    async def list_sites() -> list[str]:
        """The sites that are watched. The description is what the AI chooses the tool by: say what it answers and when to call it."""
        return sites
