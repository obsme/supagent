"""Both sides of the authentication.

Middleware   how this server gets a token for itself: OAuth2 client credentials, the consumer key and secret as HTTP Basic, an optional client
             certificate, scope and CA: what supagent does for its LLM (llm.middleware.*). The token is kept until it is about to end; a refused one
             is renewed at once.
verifier     how the token of a caller is checked: a signed token (jwt), a token the middleware is asked about (introspection), or fixed ones.
             A caller's token is never passed on: this server calls the services with its own."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import time
from typing import Any

import httpx
from fastmcp.server.auth import AccessToken, TokenVerifier
from fastmcp.server.auth.providers.introspection import IntrospectionTokenVerifier
from fastmcp.server.auth.providers.jwt import JWTVerifier

from config import tls

log = logging.getLogger("monitoring.auth")
UNSAID = 300.0                                                # seconds a token lasts when the middleware does not say


class MiddlewareError(RuntimeError):
    """No token: why, in one sentence without any secret."""


class Middleware:
    def __init__(self, cfg: dict[str, Any], seconds: float = 30.0) -> None:
        self.cfg, self._token, self._until, self._lock = cfg, "", 0.0, asyncio.Lock()
        self._http = httpx.AsyncClient(verify=tls(cfg), timeout=seconds)
        self.said: dict[str, Any] = {}                        # the last answer without its token: expires_in, scope, token_type

    async def token(self, refused: str = "") -> str:
        """A token that is good now. `refused`: the one a service just refused; several calls that meet the same refusal renew it once."""
        async with self._lock:
            if self._token and self._token != refused and time.time() < self._until:
                return self._token
            url, form = self.cfg["token_url"], {"grant_type": "client_credentials"}
            if self.cfg.get("scope"):
                form["scope"] = self.cfg["scope"]
            try:
                r = await self._http.post(url, data=form, auth=(self.cfg["consumer_key"], self.cfg["consumer_secret"]))
            except httpx.HTTPError as ex:
                raise MiddlewareError(f"the middleware {url} was not reached: {str(ex) or type(ex).__name__}; check cert_path, key_path and ca_bundle if it speaks of TLS") from ex
            if r.status_code != 200:
                raise MiddlewareError(f"the middleware {url} refused the token request (HTTP {r.status_code}: {' '.join(r.text.split())[:200]}); check the consumer key and secret, the certificate and the scope")
            try:
                body = r.json()
                token = body["access_token"]
            except (ValueError, KeyError, TypeError) as ex:
                raise MiddlewareError(f"the answer of the middleware {url} has no access_token") from ex
            lasts = _seconds(body.get("expires_in"))
            self._token, self._until = str(token), time.time() + lasts - min(float(self.cfg.get("renew_before") or 60), lasts / 2)
            self.said = {k: v for k, v in body.items() if "token" not in k or k == "token_type"}
            return self._token

    async def close(self) -> None:
        await self._http.aclose()


def _seconds(value: Any) -> float:
    try:
        got = float(value)
    except (TypeError, ValueError):
        return UNSAID
    return got if got > 0 else UNSAID


class FixedTokens(TokenVerifier):
    """One token for each caller, compared by its hash."""

    def __init__(self, tokens: dict[str, str]) -> None:
        super().__init__()
        self._kept = {name: hashlib.sha256(t.encode()).digest() for name, t in tokens.items()}

    async def verify_token(self, token: str) -> AccessToken | None:
        asked, who = hashlib.sha256(token.encode()).digest(), None
        for name, kept in self._kept.items():
            if hmac.compare_digest(asked, kept):
                who = name
        return AccessToken(token=token, client_id=who, scopes=[]) if who else None


class Reasons(logging.Handler):
    """Why a token is refused, in the log. The SDK says it at debug level only: a middleware that is not reached would be a 401 and nothing else.
    One line a minute for each reason, ten reasons a minute, never a token."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self._said: dict[str, float] = {}

    def emit(self, record: logging.LogRecord) -> None:
        if "cache hit" in str(record.msg) or str(record.msg).startswith("JWKS key lookup"):      # (the second is said again by the line after it)
            return
        why = f"the middleware answered HTTP {record.args[0]}" if str(record.msg).startswith("Token introspection failed: HTTP") and record.args else " ".join(record.getMessage().split())[:300]
        why, now = why[max(why.find("Failed to fetch JWKS"), 0):], time.monotonic()
        self._said = {k: t for k, t in self._said.items() if now - t < 60}
        if why not in self._said and len(self._said) < 10:
            self._said[why] = now
            log.warning("a token was refused: %s", why)


def _say_why() -> None:
    for name in ("jwt", "introspection"):
        sdk = logging.getLogger(f"fastmcp.server.auth.providers.{name}")
        sdk.setLevel(logging.DEBUG)
        sdk.propagate, sdk.handlers = False, [Reasons()]


def verifier(cfg: dict[str, Any]) -> TokenVerifier | None:
    """How the callers' tokens are checked, from [auth]."""
    _say_why()
    kind, scopes = cfg["kind"], list(cfg.get("scopes") or []) or None
    if kind == "tokens":
        return FixedTokens(cfg["tokens"])
    if kind == "jwt":
        if not cfg.get("audience"):
            log.warning("[auth] audience is empty: a token the middleware made for any other service is accepted here")
        return JWTVerifier(jwks_uri=cfg["jwks_url"], issuer=cfg["issuer"], audience=cfg.get("audience") or None, algorithm=cfg.get("algorithm") or None, required_scopes=scopes,
                           http_client=httpx.AsyncClient(verify=tls(cfg), timeout=10))
    if kind == "introspection":
        return IntrospectionTokenVerifier(introspection_url=cfg["url"], client_id=cfg["consumer_key"], client_secret=cfg["consumer_secret"], required_scopes=scopes, cache_ttl_seconds=60,
                                          http_client=httpx.AsyncClient(verify=tls(cfg), timeout=10))
    return None
