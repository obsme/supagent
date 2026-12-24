"""The configuration: one TOML file, its secrets in variables or files. What is wrong is said at the start, by the name of the option."""
from __future__ import annotations

import os
import ssl
import tomllib
from pathlib import Path
from typing import Any

SECRET = ("key", "token", "consumer_key", "consumer_secret")                  # (of [[api]], [middleware], [auth]; [server] key is a path)


class ConfigError(ValueError):
    """What is missing or wrong, in one sentence."""


def secret(value: Any, name: str) -> str:
    """env:NAME or file:/path, never the secret itself: this file is copied, shown and versioned."""
    kind, _s, where = str(value or "").partition(":")
    if kind == "env" and where:
        got = os.environ.get(where, "")
        if not got:
            raise ConfigError(f"{name}: the variable {where} is empty")
        return got.strip()
    if kind == "file" and where:
        try:
            got = Path(where).read_text(encoding="utf-8").strip()
        except OSError as ex:
            raise ConfigError(f"{name}: {where} cannot be read ({ex.strerror})") from ex
        if not got:
            raise ConfigError(f"{name}: {where} is empty")
        return got
    raise ConfigError(f'{name}: write "env:NAME" or "file:/path", not the secret itself' if value else f"{name} is missing")


def load(path: str | Path) -> dict[str, Any]:
    try:
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as ex:
        raise ConfigError(f"{path} cannot be read ({ex.strerror}): copy config.example.toml") from ex
    except tomllib.TOMLDecodeError as ex:
        raise ConfigError(f"{path}: {ex}") from ex
    server, auth, middleware = (dict(data.get(k) or {}) for k in ("server", "auth", "middleware"))
    kind = auth.get("kind", "")
    if kind not in ("jwt", "introspection", "tokens", "none"):
        raise ConfigError("[auth] kind is jwt, introspection, tokens or none")
    if kind == "none" and server.get("host", "127.0.0.1") not in ("127.0.0.1", "localhost", "::1"):
        raise ConfigError('[auth] kind = "none" is for this machine only: set [server] host = "127.0.0.1", or choose another kind')
    for need in {"jwt": ("jwks_url", "issuer"), "introspection": ("url", "consumer_key", "consumer_secret"), "tokens": ("tokens",)}.get(kind, ()):
        if not auth.get(need):
            raise ConfigError(f"[auth] {need} is missing (kind = {kind})")
    if kind == "introspection":
        auth.update({k: secret(auth[k], f"[auth] {k}") for k in ("consumer_key", "consumer_secret")})
    if kind == "tokens":
        auth["tokens"] = {n: secret(v, f"[auth.tokens] {n}") for n, v in auth["tokens"].items()}
    apis = [dict(a) for a in data.get("api") or []]
    for n, a in enumerate(apis, 1):
        at = f"[[api]] {a.get('name') or n}"
        a["name"], a["url"] = str(a.get("name") or f"api{n}"), str(a.get("url") or "").rstrip("/")
        if not a["url"].startswith(("http://", "https://")):
            raise ConfigError(f"{at}: url is missing")
        if a.setdefault("auth", "none") not in ("none", "middleware", "token"):
            raise ConfigError(f"{at}: auth is none, middleware or token")
        if a["auth"] == "middleware" and not middleware.get("token_url"):
            raise ConfigError(f"{at}: auth is middleware but [middleware] token_url is empty")
        a["key"] = secret(a["key"], f"{at}: key") if a.get("key") else ""
        a["token"] = secret(a.get("token"), f"{at}: token") if a["auth"] == "token" else ""
    if any(a["auth"] == "middleware" for a in apis):
        middleware.update({k: secret(middleware.get(k), f"[middleware] {k}") for k in ("consumer_key", "consumer_secret")})
    return {"server": server, "auth": auth, "middleware": middleware, "api": apis, "folder": str(Path(path).resolve().parent)}


def tls(cfg: dict[str, Any]) -> ssl.SSLContext | bool:
    """What httpx checks a server with, and the client certificate it shows: ca_bundle (a file or a folder), cert_path, key_path, verify_tls."""
    ca, cert = cfg.get("ca_bundle") or None, cfg.get("cert_path") or None
    try:
        context = ssl.create_default_context(cafile=None if ca and os.path.isdir(ca) else ca, capath=ca if ca and os.path.isdir(ca) else None)
        if cfg.get("verify_tls") is False:
            context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        if cert:
            context.load_cert_chain(cert, cfg.get("key_path") or None)
    except (OSError, ssl.SSLError) as ex:
        raise ConfigError(f"ca_bundle, cert_path or key_path cannot be used: {ex}") from ex
    return context
