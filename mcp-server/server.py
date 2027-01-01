"""An MCP server for the monitoring: the tools of supagent (its chat's `ask`, its map) for any AI assistant, and your own.

    python server.py [config.toml]

    assistant --(MCP, token of the company's middleware)--> this server --(HTTPS, its key)--> supagent --> osagg, promagg, dashboards

It holds no query and no address of a database: supagent chooses the source of a question and only reads. See README.md."""
from __future__ import annotations

import argparse
import importlib.util
import logging
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastmcp import FastMCP
from fastmcp.server.dependencies import get_access_token
from fastmcp.server.middleware import Middleware as Step
from starlette.requests import Request
from starlette.responses import JSONResponse

from auth import Middleware, verifier
from config import ConfigError, load
from remote import ToolsApi

log = logging.getLogger("monitoring.server")
SAID = """Monitoring of the production: metrics, logs and records, dashboards. For any question about a figure, a failure or a state, call `ask` with one whole question in plain \
words (the thing, the measure, the period): it finds the source by itself. Do not guess metric or field names. It compares two dates, several figures or several things in one question: \
do not split it, and add nothing that the person did not ask. Pass a short or unclear question as it is ("cpu", "srv-1"): the answer says what there is or which one to choose. Each call stands alone: repeat the thing and the period in a follow-up. A server can be written with or without its domain, several with a star (srv-par-*). \
Give the figures as they come, with their usual value and their source. Each answer ends with its status: answered; partly (say what is missing); unclear (ask again with one of its "choices", or ask \
the person which one); no_data; not_found (say that nothing here gives it, never guess a figure); not_allowed (this server's user may not query the source: say it, do not ask again); refused (it only reads); unavailable (ask again in a minute). Its "next" questions go with it: ask them as they are to look further."""


class Journal(Step):
    """One line for each call: who, which tool, how long, how it ended. Never a token, never an answer."""

    async def on_call_tool(self, context: Any, call_next: Any) -> Any:
        token, began, end = get_access_token(), time.monotonic(), "failed"
        try:
            got = await call_next(context)
            end = "ok"
            return got
        finally:
            log.info("%s ran %s: %s in %.1f s", (token.client_id if token else "") or "this machine", context.message.name, end, time.monotonic() - began)


def build(config: dict[str, Any]) -> FastMCP:
    middleware = Middleware(config["middleware"]) if any(a["auth"] == "middleware" for a in config["api"]) else None
    apis = [ToolsApi(a, middleware) for a in config["api"]]

    @asynccontextmanager
    async def life(_server: FastMCP) -> Any:
        try:
            yield {}
        finally:
            for x in (*apis, *([middleware] if middleware else [])):
                await x.close()

    server: FastMCP = FastMCP(config["server"].get("name") or "monitoring", instructions=config["server"].get("instructions") or SAID, auth=verifier(config["auth"]),
                              middleware=[Journal()], providers=apis, lifespan=life)

    @server.custom_route("/health", methods=["GET"])
    async def health(_request: Request) -> JSONResponse:
        """For the load balancer and the monitoring: open, so it says nothing but this."""
        for a in apis:
            await a.list_tools()
        away = [a.name for a in apis if a.why]
        return JSONResponse({"status": "degraded" if away else "ok", "not_reached": away})

    plugins(server, Path(config["folder"], config["server"].get("plugins") or "plugins"), config)
    return server


def plugins(server: FastMCP, folder: Path, config: dict[str, Any]) -> None:
    """Each python file of the folder that has register(server, config). One that fails is left out: the other tools stay."""
    for path in sorted(folder.glob("[!_]*.py")):
        try:
            spec = importlib.util.spec_from_file_location(f"plugin_{path.stem}", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            module.register(server, config)
            log.info("plugin %s: registered", path.stem)
        except Exception:  # pylint: disable=broad-except
            log.exception("plugin %s was left out", path.stem)


def main() -> int:
    ap = argparse.ArgumentParser(description="The MCP server of the monitoring")
    ap.add_argument("config", nargs="?", default="config.toml")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for name in ("httpx", "mcp", "fastmcp"):                  # their line for each request says nothing that Journal does not
        logging.getLogger(name).setLevel(logging.WARNING)
    try:
        config = load(ap.parse_args().config)
        server = build(config)
    except ConfigError as ex:
        print(f"config: {ex}", file=sys.stderr)
        return 2
    s = config["server"]
    pair = {"ssl_certfile": s["cert"], "ssl_keyfile": s.get("key")} if s.get("cert") else {}
    server.run(transport="http", host=s.get("host", "127.0.0.1"), port=int(s.get("port", 8460)), path="/mcp", stateless_http=True, show_banner=False, uvicorn_config={"access_log": False, **pair})
    return 0


if __name__ == "__main__":
    sys.exit(main())
