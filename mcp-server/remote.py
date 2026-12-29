"""The tools of a service, as it lists them: GET <url> gives their names, descriptions and parameters, POST <url>/<name> runs one.

Nothing of supagent is written here: a tool it gains, a description it improves, a second service that answers the same two addresses are
seen by themselves. When the service is away, the last list is still given and a call says why it cannot be answered."""
from __future__ import annotations

import asyncio
import logging
import random
import time
from typing import Any

import httpx
from fastmcp.exceptions import ToolError
from fastmcp.server.providers import Provider
from fastmcp.tools.base import Tool, ToolResult
from mcp.types import ToolAnnotations
from pydantic import Field, SkipValidation

from auth import Middleware, MiddlewareError
from config import tls

log = logging.getLogger("monitoring.remote")
AGAIN = 5.0                                                   # seconds before a service that did not answer is asked again for its list
LIST = 10.0                                                   # seconds for the list of the tools: a service that hangs never holds the others
PATIENCE = 40.0                                               # seconds a call waits for its turn when the service says it is busy (429): it costs nothing here, and a client often gives up after 60


class RemoteTool(Tool):
    api: SkipValidation[Any] = Field(exclude=True)
    remote: str = Field(exclude=True)

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        got = await self.api.call(self.remote, arguments)
        return ToolResult(content=str(got.get("text") or ""), structured_content=got["data"] if isinstance(got.get("data"), dict) else None)


class ToolsApi(Provider):
    def __init__(self, cfg: dict[str, Any], middleware: Middleware | None = None) -> None:
        super().__init__()
        self.cfg, self.name, self.url, self.middleware = cfg, cfg["name"], cfg["url"], middleware
        self._http = httpx.AsyncClient(verify=tls(cfg), timeout=httpx.Timeout(float(cfg.get("timeout") or 90), connect=10))
        self._tools: list[RemoteTool] = []
        self._until, self._lock, self.why = 0.0, asyncio.Lock(), "not asked yet"

    async def _list_tools(self) -> list[Tool]:
        if self._tools and self._lock.locked():               # somebody is asking for it: the last list, at once
            return list(self._tools)
        async with self._lock:
            if time.monotonic() >= self._until:
                try:
                    body = await self._send("GET", self.url)
                    self._tools = [self._tool(t) for t in body.get("tools") or [] if isinstance(t, dict) and t.get("name")]
                    self._until, self.why = time.monotonic() + float(self.cfg.get("refresh") or 60), ""
                except ToolError as ex:
                    if self.why != str(ex):
                        log.warning("%s: its tools were not read: %s", self.name, ex)
                    self._until, self.why = time.monotonic() + AGAIN, str(ex)
            return list(self._tools)

    def _tool(self, t: dict[str, Any]) -> RemoteTool:
        return RemoteTool(name=f"{self.cfg.get('prefix') or ''}{t['name']}", description=str(t.get("description") or ""), parameters=t.get("parameters") or {"type": "object", "properties": {}},
                          annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False), api=self, remote=str(t["name"]))

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return await self._send("POST", f"{self.url}/{name}", arguments)

    async def _send(self, method: str, url: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        """The answer, or a sentence for the AI (ToolError): never an address with a secret, never a page of a gateway."""
        token, renewed, until = "", False, time.monotonic() + PATIENCE
        while True:
            head = {"Accept": "application/json", **({"X-Supagent-Key": self.cfg["key"]} if self.cfg["key"] else {})}
            try:
                if self.cfg["auth"] == "middleware" and self.middleware is not None:
                    token = await self.middleware.token(refused=token if renewed else "")
                    head["Authorization"] = f"Bearer {token}"
                elif self.cfg["auth"] == "token":
                    head["Authorization"] = f"Bearer {self.cfg['token']}"
                r = await self._http.request(method, url, json=body, headers=head, **({"timeout": LIST} if method == "GET" else {}))
            except MiddlewareError as ex:
                raise ToolError(str(ex)) from ex
            except httpx.TimeoutException as ex:
                raise ToolError(f"{self.name} did not answer within {LIST if method == 'GET' else self.cfg.get('timeout') or 90:g} s" + ("" if method == "GET" else ": ask for a shorter period or one thing")) from ex
            except httpx.HTTPError as ex:
                raise ToolError(f"{self.name} was not reached: {str(ex) or type(ex).__name__}") from ex
            if r.status_code == 401 and self.cfg["auth"] == "middleware" and not renewed:
                renewed = True                                # (ended or taken back before its time)
                continue
            if r.status_code == 429 and (left := until - time.monotonic()) > 0:      # (not all of them at the same second)
                await asyncio.sleep(min(10.0, left, _wait(r.headers.get("Retry-After")) * random.uniform(0.5, 1.0)))
                continue
            try:
                got = r.json()
            except ValueError:
                got = None
            if r.status_code == 200 and isinstance(got, dict):
                return got
            said = got.get("error") if isinstance(got, dict) and isinstance(got.get("error"), str) else ""
            if not said and r.is_redirect:
                said = f"sent to {httpx.URL(r.headers.get('Location', '')).copy_with(query=None)}: correct url"
            raise ToolError(f"{self.name}: {said or f'HTTP {r.status_code}, not an answer of the tools API'}")

    async def close(self) -> None:
        await self._http.aclose()


def _wait(value: str | None) -> float:
    try:
        return max(0.5, float(value or 2))
    except ValueError:
        return 2.0
