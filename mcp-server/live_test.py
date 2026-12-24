"""The whole way, for real: a token of your middleware as supagent gets it, the MCP server, supagent, promagg and osagg.

    export MCP_URL=https://mcp.example:8460/mcp
    export TOKEN_URL=https://middleware.example/oauth2/token CONSUMER_KEY=... CONSUMER_SECRET_FILE=/etc/mcp/assistant.secret
    # as in supagent's settings, when they are set there: SCOPE, CERT_PATH, KEY_PATH, CA_BUNDLE, VERIFY_TLS=no
    python live_test.py --token-only        which kind of token it is, and the [auth] to write in config.toml
    python live_test.py --cpu "cpu usage of <a server> yesterday" --jobs "how many failed jobs yesterday?"

MCP_TOKEN instead of the middleware: a fixed token. No secret and no token is printed. The exit code is 1 when a step failed."""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from fastmcp import Client
from fastmcp.client.auth import BearerAuth

from auth import Middleware
from config import tls

E = os.environ.get
FAILED: list[str] = []


def step(ok: bool, what: str, more: str = "") -> bool:
    print(f"{'OK    ' if ok else 'FAILED'}  {what}" + (f"\n        {more}" if more else ""), flush=True)
    if not ok:
        FAILED.append(what)
    return ok


def settings() -> dict[str, Any]:
    secret = E("CONSUMER_SECRET", "") or (Path(E("CONSUMER_SECRET_FILE", "")).read_text(encoding="utf-8").strip() if E("CONSUMER_SECRET_FILE") else "")
    return {"token_url": E("TOKEN_URL", ""), "consumer_key": E("CONSUMER_KEY", ""), "consumer_secret": secret, "scope": E("SCOPE", ""), "cert_path": E("CERT_PATH", ""), "key_path": E("KEY_PATH", ""),
            "ca_bundle": E("CA_BUNDLE", ""), "verify_tls": E("VERIFY_TLS", "yes").lower() not in ("no", "false", "0")}


def ways(cfg: dict[str, Any]) -> str:
    """The lines of [auth] for the way to the middleware: what this script needed to reach it, the server needs too."""
    return "".join(f"{k} = {json.dumps(cfg[k])}\n" for k in ("ca_bundle", "cert_path", "key_path") if cfg[k]) + ("" if cfg["verify_tls"] else "verify_tls = false\n")


def claims(token: str) -> dict[str, Any] | None:
    """What a signed token says (not checked here); None: the token says nothing by itself."""
    try:
        head, body, _sign = token.split(".")
        json.loads(base64.urlsafe_b64decode(head + "=" * (-len(head) % 4)))
        got = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return got if isinstance(got, dict) else None
    except ValueError:
        return None


async def about(token: str, cfg: dict[str, Any], said: dict[str, Any]) -> None:
    c = claims(token)
    if c is None:
        print('        This token says nothing by itself. In config.toml:\n\n[auth]\nkind = "introspection"\nurl = "<the introspection address of your middleware (RFC 7662)>"\n'
              'consumer_key = "env:MCP_CONSUMER_KEY"\nconsumer_secret = "env:MCP_CONSUMER_SECRET"\n' + ways(cfg))
        return
    keys, issuer = "", str(c.get("iss") or "")
    if issuer.startswith("https://"):
        try:
            async with httpx.AsyncClient(verify=tls(cfg), timeout=10) as http:
                keys = str((await http.get(issuer.rstrip("/") + "/.well-known/openid-configuration")).json().get("jwks_uri") or "")
        except (httpx.HTTPError, ValueError, AttributeError):
            pass
    print(f"        A signed token (JWT). It says: {', '.join(sorted(c))}; it lasts {said.get('expires_in', '?')} s. In config.toml:\n\n[auth]\nkind = \"jwt\"\n"
          f"jwks_url = \"{keys or '<the address of the public keys of your middleware>'}\"\nissuer = \"{issuer or '<none in the token: ask the team of the middleware>'}\"\n"
          f"audience = {json.dumps(c.get('aud') or '')}" + ("" if c.get("aud") else "      # none in the token: ask for one, or every token of the middleware opens the server") + "\n"
          f"scopes = []                # in the token: {c.get('scope') or c.get('scp') or 'none'}\n" + ways(cfg))


async def main() -> int:
    ap = argparse.ArgumentParser(description="The MCP server tested for real")
    ap.add_argument("--token-only", action="store_true", help="only which kind of token the middleware gives")
    ap.add_argument("--cpu", default="cpu usage of all servers yesterday", help="must be asked of Prometheus (promagg)")
    ap.add_argument("--jobs", default="how many failed jobs yesterday?", help="must be asked of OpenSearch (osagg)")
    a = ap.parse_args()
    cfg, token = settings(), E("MCP_TOKEN", "")
    if not token:
        try:
            m = Middleware(cfg)
            token = await m.token()
            step(True, "the middleware gave a token (client credentials, Basic" + (", client certificate" if cfg["cert_path"] else "") + ")")
        except Exception as ex:  # pylint: disable=broad-except
            step(False, "the middleware gives a token", str(ex))
            return 1
        await about(token, cfg, m.said)
    if a.token_only:
        return 0
    url, ask = E("MCP_URL", "http://127.0.0.1:8460/mcp"), {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    head = {"Accept": "application/json, text/event-stream"}
    async with httpx.AsyncClient(verify=tls(cfg), timeout=15) as http:
        try:
            for what, more in (("no token", {}), ("a wrong token", {"Authorization": "Bearer wrong"})):
                r = await http.post(url, json=ask, headers={**head, **more})
                step(r.status_code == 401, f"{what} is refused", "" if r.status_code == 401 else f"HTTP {r.status_code}: this server is open")
        except httpx.HTTPError as ex:
            step(False, f"{url} is reached", str(ex) or type(ex).__name__)
            return 1

    def with_tls(headers: dict[str, str] | None = None, timeout: Any = None, auth: Any = None, **more: Any) -> httpx.AsyncClient:
        return httpx.AsyncClient(headers=headers, timeout=timeout or 120, auth=auth, verify=tls(cfg), **more)
    try:
        from fastmcp.client.transports import StreamableHttpTransport

        async with Client(StreamableHttpTransport(url, auth=BearerAuth(token), httpx_client_factory=with_tls), timeout=120) as c:
            tools = {t.name: t for t in await c.list_tools()}
            step("ask" in tools, f"{len(tools)} tools: {', '.join(sorted(tools))}", "" if "ask" in tools else "supagent was not reached: see the log of the server and /health")
            for q, want in ((a.cpu, "promagg"), (a.jobs, "osagg")):
                if "ask" not in tools:
                    break
                began = time.monotonic()
                got = await c.call_tool("ask", {"question": q}, raise_on_error=False)
                text, data = " ".join(x.text for x in got.content if hasattr(x, "text")), got.structured_content or {}
                engines = ", ".join(dict.fromkeys(s["engine"] for s in data.get("sources") or [])) or "no source"
                step(not got.is_error and want in engines and bool(data.get("rows")), f"\u201c{q}\u201d is asked of {want} ({time.monotonic() - began:.1f} s)",
                     f"asked of: {engines}; decided by {data.get('decided_by') or '-'}; {len(data.get('rows') or [])} rows; {' '.join(text.split())[:220]}")
    except Exception as ex:  # pylint: disable=broad-except
        step(False, "the MCP server answers with this token", (str(ex) or type(ex).__name__) + (": its log says why (\"a token was refused: ...\")" if "401" in str(ex) else ""))
    print("\nALL GOOD" if not FAILED else f"\n{len(FAILED)} FAILED: {'; '.join(FAILED)}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
