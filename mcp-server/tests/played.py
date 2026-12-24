"""What the tests talk to: a middleware that gives tokens as a company's does, and a supagent with its two addresses. Real servers on this
machine, so that the program under test is the real one, with its real HTTP."""
from __future__ import annotations

import asyncio
import base64
import socket
import threading
import time
from typing import Any

import uvicorn
from fastmcp.server.auth.providers.jwt import RSAKeyPair
from joserfc import jwk
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

ISSUER, AUDIENCE = "https://middleware.test", "monitoring-mcp"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Served:
    """An application served by a thread; `stop` and `start` again on the same port: a service that goes away and comes back."""

    def __init__(self, app: Any, port: int = 0, **tls: Any) -> None:
        self.app, self.port, self.tls, self._server = app, port or free_port(), tls, None
        self.url = f"{'https' if tls else 'http'}://127.0.0.1:{self.port}"

    def start(self) -> "Served":
        self._server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="error", **self.tls))
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        until = time.time() + 10
        while not self._server.started:
            if time.time() > until:
                raise RuntimeError("the played service did not start")
            time.sleep(0.02)
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
            self._thread.join(10)
            self._server = None


class PlayedMiddleware:
    """OAuth2 client credentials with HTTP Basic; the tokens are signed (jwt) or say nothing (opaque: ask /introspect)."""

    def __init__(self, kind: str = "jwt", lasts: int = 3600) -> None:
        self.kind, self.lasts, self.keys, self.asked, self.given = kind, lasts, RSAKeyPair.generate(), [], {}
        self.clients = {"assistant": ("s3cret", "monitoring:read"), "mcp": ("s3cret-2", ""), "other": ("s3cret-3", "monitoring:read")}
        self.app = Starlette(routes=[Route("/token", self.token, methods=["POST"]), Route("/jwks", self.jwks), Route("/introspect", self.introspect, methods=["POST"])])

    def _client(self, request: Request) -> str:
        kind, _s, said = request.headers.get("Authorization", "").partition(" ")
        name, _s, secret = base64.b64decode(said or "").decode().partition(":") if kind == "Basic" else ("", "", "")
        return name if self.clients.get(name, ("",))[0] == secret and secret else ""

    def make(self, client: str, audience: str = AUDIENCE, lasts: int | None = None, issuer: str = ISSUER, keys: RSAKeyPair | None = None, scope: str | None = None) -> str:
        lasts = self.lasts if lasts is None else lasts
        scope = self.clients[client][1] if scope is None else scope
        if self.kind == "opaque":
            token = f"opaque-{client}-{len(self.given)}"
        else:
            token = (keys or self.keys).create_token(subject=client, issuer=issuer, audience=audience, scopes=scope.split(), expires_in_seconds=lasts, additional_claims={"client_id": client, "n": len(self.given)}, kid="k1")
        self.given[token] = {"active": True, "client_id": client, "scope": scope, "exp": int(time.time()) + lasts, "iss": issuer}
        return token

    async def token(self, request: Request) -> Response:
        form = dict((await request.form()).items())
        client = self._client(request)
        self.asked.append((client, form))
        if not client:
            return JSONResponse({"error": "invalid_client"}, 401)
        if form.get("grant_type") != "client_credentials":
            return JSONResponse({"error": "unsupported_grant_type"}, 400)
        return JSONResponse({"access_token": self.make(client, AUDIENCE if client == "assistant" else "somebody-else"), "token_type": "Bearer", "expires_in": str(self.lasts), "scope": self.clients[client][1]})

    async def jwks(self, _request: Request) -> Response:
        key = jwk.import_key(self.keys.public_key, "RSA").as_dict(private=False)
        return JSONResponse({"keys": [{**key, "kid": "k1", "use": "sig", "alg": "RS256"}]})

    async def introspect(self, request: Request) -> Response:
        if not self._client(request):
            return JSONResponse({"error": "invalid_client"}, 401)
        got = self.given.get(str((await request.form()).get("token")), {"active": False})
        return JSONResponse(got if got.get("exp", 0) > time.time() else {"active": False})


class PlayedSupagent:
    """GET and POST /supagent/api/tools as supagent 0.18.0 answers them, behind a gateway that wants a token of the middleware."""

    KEY = "sup_played"

    def __init__(self, middleware: PlayedMiddleware | None = None) -> None:
        self.middleware, self.calls, self.busy, self.page, self.hangs = middleware, [], 0, False, 0.0
        word = {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"], "additionalProperties": False}
        self.tools = [{"name": "ask", "description": "Answers a question with figures.", "parameters": word}, {"name": "system_map", "description": "What is watched.", "parameters": {"type": "object", "properties": {}}}]
        self.app = Starlette(routes=[Route("/supagent/api/tools", self.list), Route("/supagent/api/tools/{name}", self.run, methods=["POST"])])

    def _refused(self, request: Request) -> Response | None:
        if self.page:
            return Response("<html>Bad gateway, internal-host-7</html>", 502, media_type="text/html")
        if self.middleware is not None:
            token = request.headers.get("Authorization", "").partition(" ")[2]
            if self.middleware.given.get(token, {}).get("exp", 0) <= time.time():
                return JSONResponse({"fault": "token expired"}, 401)
        if request.headers.get("X-Supagent-Key") != self.KEY:
            return JSONResponse({"error": "A key is needed"}, 401)
        return None

    async def list(self, request: Request) -> Response:
        await asyncio.sleep(self.hangs)
        return self._refused(request) or JSONResponse({"name": "supagent", "version": "0.18.0", "tools": self.tools})

    async def run(self, request: Request) -> Response:
        if (no := self._refused(request)) is not None:
            return no
        name, body = request.path_params["name"], await request.json()
        self.calls.append((name, body))
        if self.busy > 0:
            self.busy -= 1
            return JSONResponse({"error": "Other questions are being answered"}, 429, headers={"Retry-After": "0.1"})
        if name != "ask":
            return JSONResponse({"tool": name, "text": f"{name} ran"})
        q = str(body.get("question") or "")
        engine = "Prometheus (promagg)" if "cpu" in q.lower() else "OpenSearch (osagg)"
        if "boom" in q:
            return JSONResponse({"error": "Not read: the source is away"}, 500)
        return JSONResponse({"tool": "ask", "text": f"**42**, asked of {engine}", "data": {"sources": [{"engine": engine, "name": "x"}], "rows": [{"value": 42}], "decided_by": "routing", "llm_calls": 0}})
