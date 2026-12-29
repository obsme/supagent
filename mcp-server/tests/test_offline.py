"""The real server program against a played middleware and a played supagent: no network, no account. Run: python -m pytest tests"""
from __future__ import annotations

import asyncio
import datetime as dt
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import httpx
import pytest
from fastmcp import Client
from fastmcp.client.auth import BearerAuth

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT)]

from played import AUDIENCE, ISSUER, PlayedMiddleware, PlayedSupagent, RSAKeyPair, Served, free_port  # noqa: E402

from auth import Middleware, MiddlewareError  # noqa: E402
from config import ConfigError, load  # noqa: E402

SECRETS = {"T_KEY": PlayedSupagent.KEY, "T_CK": "mcp", "T_CS": "s3cret-2", "T_FIXED": "fixed-token-1"}


class Program:
    """server.py in its own process, as it is run."""

    def __init__(self, folder: Path, text: str, name: str = "config.toml") -> None:
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        (folder / name).write_text(text.replace("PORT", str(self.port)), encoding="utf-8")
        self.out = open(folder / "server.log", "w+", encoding="utf-8")
        self.run = subprocess.Popen([sys.executable, str(ROOT / "server.py"), str(folder / name)], env={**os.environ, **SECRETS}, stdout=self.out, stderr=subprocess.STDOUT)
        until = time.time() + 30
        while True:
            try:
                httpx.get(self.url + "/health", timeout=5)
                return
            except httpx.HTTPError:
                if self.run.poll() is not None or time.time() > until:
                    raise RuntimeError(self.log())
                time.sleep(0.1)

    def log(self) -> str:
        self.out.flush()
        return Path(self.out.name).read_text(encoding="utf-8")

    def stop(self) -> None:
        self.run.terminate()
        self.run.wait(10)
        self.out.close()


def tools(url: str, token: str) -> list:
    async def go():
        async with Client(url + "/mcp", auth=BearerAuth(token) if token else None) as c:
            return await c.list_tools()
    return asyncio.run(go())


def call(url: str, token: str, name: str, **args):
    async def go():
        async with Client(url + "/mcp", auth=BearerAuth(token) if token else None) as c:
            return await c.call_tool(name, args, raise_on_error=False)
    return asyncio.run(go())


def status(url: str, token: str | None) -> int:
    head = {"Accept": "application/json, text/event-stream", **({"Authorization": f"Bearer {token}"} if token else {})}
    return httpx.post(url + "/mcp", headers=head, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, timeout=10).status_code


def text_of(api: str, auth: str, middleware: str = "", way: str = "none", server: str = "") -> str:
    return f'''[server]
port = PORT
{server}
[auth]
{auth}
[middleware]
token_url = "{middleware}/token"
consumer_key = "env:T_CK"
consumer_secret = "env:T_CS"
[[api]]
name = "supagent"
url = "{api}/supagent/api/tools"
key = "env:T_KEY"
auth = "{way}"
refresh = 1
timeout = 20
'''


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """Signed tokens, a gateway in front of supagent that wants the middleware's token: the whole way."""
    middleware = PlayedMiddleware()
    supagent = PlayedSupagent(middleware)
    m, s = Served(middleware.app).start(), Served(supagent.app).start()
    folder = tmp_path_factory.mktemp("jwt")
    (folder / "plugins").mkdir()
    (folder / "plugins" / "sites.py").write_text((ROOT / "plugins" / "_example.py").read_text(encoding="utf-8"), encoding="utf-8")
    (folder / "plugins" / "broken.py").write_text("raise RuntimeError('no')\n", encoding="utf-8")
    p = Program(folder, text_of(s.url, f'kind = "jwt"\njwks_url = "{m.url}/jwks"\nissuer = "{ISSUER}"\naudience = "{AUDIENCE}"\nscopes = ["monitoring:read"]', m.url, "middleware"))
    p.middleware, p.supagent, p.served = middleware, supagent, s
    yield p
    p.stop()
    m.stop()
    s.stop()


# ---- who may call
def test_a_token_of_the_middleware_opens_it(world):
    got = {t.name: t for t in tools(world.url, world.middleware.make("assistant"))}
    assert set(got) == {"ask", "system_map", "list_sites"} and got["ask"].inputSchema["required"] == ["question"] and got["ask"].annotations.readOnlyHint


@pytest.mark.parametrize("why", ["none", "nonsense", "expired", "another audience", "another issuer", "signed by somebody else", "without the scope"])
def test_anything_else_is_refused(world, why):
    m = world.middleware
    token = {"none": None, "nonsense": "abc.def.ghi", "expired": m.make("assistant", lasts=-60), "another audience": m.make("assistant", audience="billing"), "another issuer": m.make("assistant", issuer="https://else.test"),
             "signed by somebody else": m.make("assistant", keys=RSAKeyPair.generate()), "without the scope": m.make("assistant", scope="")}[why]
    assert status(world.url, token) in (401, 403)
    assert status(world.url, m.make("assistant")) == 200


# ---- the calls
def test_the_questions_go_through_with_the_servers_own_token(world):
    mine = world.middleware.make("assistant")
    cpu, jobs = call(world.url, mine, "ask", question="cpu usage of srv-1 yesterday"), call(world.url, mine, "ask", question="how many failed jobs yesterday?")
    assert cpu.structured_content["sources"][0]["engine"] == "Prometheus (promagg)" and jobs.structured_content["sources"][0]["engine"] == "OpenSearch (osagg)"
    assert "42" in cpu.content[0].text and world.supagent.calls[-1] == ("ask", {"question": "how many failed jobs yesterday?"})
    assert ("mcp", {"grant_type": "client_credentials"}) in world.middleware.asked       # its own key, never the caller's token
    assert call(world.url, mine, "list_sites").data == ["north", "south"]
    log = world.log()
    assert "assistant ran ask: ok" in log and "plugin broken was left out" in log and mine not in log and "s3cret" not in log and PlayedSupagent.KEY not in log


def test_a_refused_token_is_renewed_once_and_the_call_answers(world):
    call(world.url, world.middleware.make("assistant"), "ask", question="cpu")
    before = len(world.middleware.asked)
    for t, said in world.middleware.given.items():
        if said["client_id"] == "mcp":
            said["exp"] = 0                                   # taken back before its end
    got = call(world.url, world.middleware.make("assistant"), "ask", question="cpu")
    assert not got.is_error and len(world.middleware.asked) == before + 1


def test_a_busy_service_is_asked_again_and_an_error_is_a_sentence(world):
    mine = world.middleware.make("assistant")
    world.supagent.busy = 12                                  # (many programs at the same moment: it waits for its turn)
    assert not call(world.url, mine, "ask", question="cpu").is_error and world.supagent.busy == 0
    got = call(world.url, mine, "ask", question="boom")
    assert got.is_error and got.content[0].text == "supagent: Not read: the source is away"
    world.supagent.page = True                                # a gateway's page is not shown to the AI
    got = call(world.url, mine, "ask", question="cpu")
    world.supagent.page = False
    assert got.is_error and "HTTP 502" in got.content[0].text and "internal-host" not in got.content[0].text


def test_it_waits_for_its_turn_and_not_for_ever(monkeypatch):
    import remote
    from fastmcp.exceptions import ToolError

    asked = []

    def busy(request):
        asked.append(time.monotonic())
        return httpx.Response(429, json={"error": "Other questions are being answered"}, headers={"Retry-After": "0.1"})

    async def go():
        api = remote.ToolsApi({"name": "supagent", "url": "http://supagent.test/tools", "key": "k", "auth": "none"})
        api._http = httpx.AsyncClient(transport=httpx.MockTransport(busy))
        await api.call("ask", {"question": "cpu"})
    monkeypatch.setattr(remote, "PATIENCE", 1.2)
    with pytest.raises(ToolError, match="Other questions are being answered"):
        asyncio.run(go())
    assert len(asked) > 2 and asked[-1] - asked[0] < 3


def test_a_new_tool_appears_by_itself_and_a_service_that_is_away_is_said(world):
    mine = world.middleware.make("assistant")
    world.supagent.tools.append({"name": "clickhouse_status", "description": "New.", "parameters": {"type": "object", "properties": {}}})
    time.sleep(1.1)
    assert "clickhouse_status" in {t.name for t in tools(world.url, mine)}
    assert call(world.url, mine, "clickhouse_status").content[0].text == "clickhouse_status ran"
    world.served.stop()
    time.sleep(1.1)
    assert "ask" in {t.name for t in tools(world.url, mine)}                              # the last list stays
    got = call(world.url, mine, "ask", question="cpu")
    assert got.is_error and "was not reached" in got.content[0].text
    assert httpx.get(world.url + "/health").json() == {"status": "degraded", "not_reached": ["supagent"]}
    world.served.start()
    assert not call(world.url, mine, "ask", question="cpu").is_error


def test_a_service_that_hangs_holds_nobody(world):
    mine = world.middleware.make("assistant")
    assert tools(world.url, mine)
    world.supagent.hangs = 4.0
    time.sleep(1.1)                                           # the list is old: the next request asks for it again
    with ThreadPoolExecutor(5) as pool:
        began = time.monotonic()
        some = [pool.submit(call, world.url, mine, "ask", question="cpu") for _ in range(5)]
        ends = sorted((s.result().is_error, round(time.monotonic() - began, 1)) for s in as_completed(some))
    world.supagent.hangs = 0.0
    assert not any(bad for bad, _t in ends) and ends[0][1] < 3 and ends[3][1] < 3, ends      # one waits for the list, the others answer


# ---- the other kinds of tokens
def test_tokens_the_middleware_is_asked_about(tmp_path):
    middleware, supagent = PlayedMiddleware("opaque"), PlayedSupagent()
    m, s = Served(middleware.app).start(), Served(supagent.app)                          # supagent is not there yet: the server starts
    p = Program(tmp_path, text_of(s.url, f'kind = "introspection"\nurl = "{m.url}/introspect"\nconsumer_key = "env:T_CK"\nconsumer_secret = "env:T_CS"'))
    try:
        mine = middleware.make("assistant")
        assert status(p.url, "unknown") == status(p.url, None) == 401 and tools(p.url, mine) == []
        s.start()
        until = time.time() + 15
        while time.time() < until and not tools(p.url, mine):
            time.sleep(0.5)
        assert not call(p.url, mine, "ask", question="cpu").is_error
        assert status(p.url, middleware.make("assistant", lasts=-5)) == 401
    finally:
        p.stop()
        m.stop()
        s.stop()


def test_fixed_tokens(tmp_path):
    s = Served(PlayedSupagent().app).start()
    p = Program(tmp_path, text_of(s.url, 'kind = "tokens"\ntokens = { bi = "env:T_FIXED" }'))
    try:
        assert status(p.url, "fixed-token-2") == status(p.url, None) == 401
        assert not call(p.url, SECRETS["T_FIXED"], "ask", question="cpu").is_error and "bi ran ask: ok" in p.log()
    finally:
        p.stop()
        s.stop()


# ---- the token of this server, with a client certificate, as supagent does
@pytest.fixture(scope="module")
def certificates(tmp_path_factory):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    folder, now = tmp_path_factory.mktemp("pki"), dt.datetime.now(dt.timezone.utc)

    def make(name, by=None):
        key = ec.generate_private_key(ec.SECP256R1())
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
        b = x509.CertificateBuilder().subject_name(subject).issuer_name(by[0].subject if by else subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
        b = b.not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=2)).add_extension(x509.BasicConstraints(ca=by is None, path_length=None), critical=True)
        import ipaddress
        b = b.add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
        if by is None:
            b = b.add_extension(x509.KeyUsage(True, False, False, False, False, True, True, False, False), critical=True)
        b = b.add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        b = b.add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key((by[1] if by else key).public_key()), critical=False)
        cert = b.sign(by[1] if by else key, hashes.SHA256())
        (folder / f"{name}.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        (folder / f"{name}.key").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        return cert, key
    ca = make("ca")
    make("server", ca)
    make("client", ca)
    return folder


def test_a_client_certificate_and_the_companys_ca(certificates):
    import ssl

    c, played = certificates, PlayedMiddleware(lasts=100)
    m = Served(played.app, ssl_certfile=str(c / "server.crt"), ssl_keyfile=str(c / "server.key"), ssl_ca_certs=str(c / "ca.crt"), ssl_cert_reqs=ssl.CERT_REQUIRED).start()
    good = {"token_url": m.url + "/token", "consumer_key": "mcp", "consumer_secret": "s3cret-2", "scope": "a b", "ca_bundle": str(c / "ca.crt"), "cert_path": str(c / "client.crt"), "key_path": str(c / "client.key")}

    async def go():
        x = Middleware(good)
        one, two = await asyncio.gather(x.token(), x.token())
        assert one == two and played.asked == [("mcp", {"grant_type": "client_credentials", "scope": "a b"})] and 45 < x._until - time.time() < 55      # half of its life is kept at most
        assert await x.token(refused=one) != one and "access_token" not in x.said
        for wrong, said in (({"cert_path": ""}, "was not reached"), ({"ca_bundle": ""}, "was not reached"), ({"consumer_secret": "no"}, "refused the token request (HTTP 401")):
            with pytest.raises(MiddlewareError) as ex:
                await Middleware({**good, **wrong}).token()
            assert said in str(ex.value) and "s3cret" not in str(ex.value)
    try:
        asyncio.run(go())
    finally:
        m.stop()


@pytest.mark.parametrize("complete", [True, False])
def test_the_lines_to_copy_are_enough(certificates, tmp_path, complete):
    """live_test.py --token-only, its lines pasted in config.toml, the server started: with a company's CA and a client certificate too."""
    import ssl

    c, played = certificates, PlayedMiddleware()
    m = Served(played.app, ssl_certfile=str(c / "server.crt"), ssl_keyfile=str(c / "server.key"), ssl_ca_certs=str(c / "ca.crt"), ssl_cert_reqs=ssl.CERT_REQUIRED).start()
    s = Served(PlayedSupagent().app).start()
    env = {**os.environ, "TOKEN_URL": m.url + "/token", "CONSUMER_KEY": "assistant", "CONSUMER_SECRET": "s3cret", "CA_BUNDLE": str(c / "ca.crt"), "CERT_PATH": str(c / "client.crt"), "KEY_PATH": str(c / "client.key")}
    try:
        got = subprocess.run([sys.executable, str(ROOT / "live_test.py"), "--token-only"], env=env, capture_output=True, text=True, timeout=60, check=False).stdout
        lines = got[got.index("[auth]\n") + 7:].replace("<the address of the public keys of your middleware>", m.url + "/jwks")
        assert "s3cret" not in got
        p = Program(tmp_path, text_of(s.url, lines if complete else "\n".join(x for x in lines.splitlines() if not x.startswith("ca_bundle"))))
        try:
            token = played.make("assistant")
            assert status(p.url, token) == (200 if complete else 401), lines + p.log()
            assert complete or status(p.url, "abc.def.ghi") == status(p.url, token) == 401 and p.log().count("a token was refused: Failed to fetch JWKS") == 1 and token not in p.log(), p.log()
        finally:
            p.stop()
    finally:
        m.stop()
        s.stop()


# ---- the configuration
@pytest.mark.parametrize("change, said", [
    (('key = "env:T_KEY"', 'key = "sup_written_here"'), 'write "env:NAME" or "file:/path"'), (('"env:T_KEY"', '"env:T_NOTHING"'), "the variable T_NOTHING is empty"), (('"env:T_KEY"', '"file:/nowhere"'), "/nowhere cannot be read"),
    (('kind = "none"', 'kind = "none"\n[x]\n[server.x]'), ""), (('kind = "none"', 'kind = "open"'), "kind is jwt"), (('kind = "none"', 'kind = "jwt"'), "jwks_url is missing"),
    (("port = PORT", 'port = 1\nhost = "0.0.0.0"'), "for this machine only"), (('auth = "none"', 'auth = "basic"'), "auth is none, middleware or token"), (("[auth]", "[auth"), "config.toml")])
def test_a_wrong_configuration_is_said(tmp_path, monkeypatch, change, said):
    for k, v in SECRETS.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("T_NOTHING", raising=False)
    path = tmp_path / "config.toml"
    path.write_text(text_of("http://127.0.0.1:1", 'kind = "none"').replace(*change).replace("PORT", "1"), encoding="utf-8")
    if not said:
        assert load(path)["api"][0]["key"] == PlayedSupagent.KEY
        return
    with pytest.raises(ConfigError) as ex:
        load(path)
    assert said in str(ex.value) and "sup_written_here" not in str(ex.value)


def test_the_example_can_be_read(tmp_path, monkeypatch):
    for k in ("MCP_CONSUMER_KEY", "MCP_CONSUMER_SECRET", "SUPAGENT_KEY"):
        monkeypatch.setenv(k, "x")
    assert load(ROOT / "config.example.toml")["auth"]["kind"] == "jwt"


def test_the_live_script_says_each_step(world):
    """live_test.py itself, against what is played: it passes here, and fails with a wrong secret."""
    m = world.middleware
    env = {**os.environ, "MCP_URL": world.url + "/mcp", "MCP_TOKEN": m.make("assistant")}
    got = subprocess.run([sys.executable, str(ROOT / "live_test.py")], env=env, capture_output=True, text=True, timeout=60, check=False)
    assert got.returncode == 0 and "ALL GOOD" in got.stdout and "promagg" in got.stdout and "osagg" in got.stdout, got.stdout + got.stderr
    assert env["MCP_TOKEN"] not in got.stdout
    got = subprocess.run([sys.executable, str(ROOT / "live_test.py")], env={**env, "MCP_TOKEN": "wrong"}, capture_output=True, text=True, timeout=60, check=False)
    assert got.returncode == 1 and "FAILED" in got.stdout
