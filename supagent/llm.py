"""The LLM: an OpenAI-compatible chat completions API with tool calls.

Authentication (setting llm.auth):
  none        no header (a local server)
  token       a fixed access token: Authorization: Bearer <llm.token>
  middleware  a token from the company middleware (OAuth2 client credentials): POST
              grant_type=client_credentials to llm.middleware.token_url, with the consumer
              key / secret as HTTP Basic and, when set, a client certificate (mutual TLS); the
              answer's access_token is used until expires_in minus llm.middleware.renew_before
              seconds, then a new one is asked for. An LLM answer 401 renews it once.
Only `requests` is needed (it comes with Superset).
"""

from __future__ import annotations

import contextvars
import datetime
import hashlib
import json
import logging
import re
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator

import requests

RETRY_STATUS = {429, 500, 502, 503, 504}
# a busy or restarting server (llama.cpp answers 503 "Loading model" for a minute or two): about 3 minutes
_TEMPLATE_KWARGS: dict[str, bool] = {}     # base URL -> accepts chat_template_kwargs
_CHOICE: dict[str, bool] = {}       # servers that accept tool_choice "required" (unknown: tried)
_EFFORT: dict[str, bool] = {}       # servers that accept reasoning_effort (unknown: tried)
_NONE: dict[str, bool] = {}         # servers that accept tool_choice "none" (unknown: tried)
_FORMS: dict[str, bool] = {}        # (0.18.0) servers that write a JSON answer to a schema (response_format; unknown: tried)
_REASONING: dict[str, bool] = {}    # base URL|model -> a model that reasons before each answer (seen in its answers)
# (0.10.7) models that always reason before they answer, their reasoning counted in max_tokens (gpt-oss: the harmony
# analysis channel, no enable_thinking): known by name before their first answer, else by what they answer
REASONS_BY_NAME = re.compile(r"gpt-oss|deepseek-r1|\bqwq\b|reasoner|magistral|(?<![\w-])o[134](?:-mini|-pro)?(?![\w-])", re.I)
REASONING_TOKENS = 4096     # what such a model may spend reasoning, on top of the tokens its answer is given
# the harmony format of gpt-oss, when the server or a gateway did not read it: its tokens, its final channel, a
# tool call written in the commentary channel, or the same with the special tokens dropped ("analysis...assistantfinal")
HARMONY_TOKEN = re.compile(r"<\|(?:start|end|return|call|channel|message|constrain)\|>")
HARMONY_FINAL = re.compile(r"<\|channel\|>\s*final\s*<\|message\|>", re.I)
HARMONY_JOINED = re.compile(r"^\s*analysis.*?assistantfinal", re.S | re.I)
HARMONY_CALL = re.compile(r"\bto=functions\.([A-Za-z_][\w.-]*)")
# a request longer than the model's context (llama.cpp answers it with HTTP 400): never read as a refused field
CONTEXT_ERROR = re.compile(r"exceeds? the available context|exceed_context_size|context (?:size|length|window)|"
                           r"maximum context length|too many tokens|prompt is too long", re.I)
RETRY_DELAYS = (2.0, 5.0, 10.0, 20.0, 30.0, 45.0, 60.0)
# (0.10.7) a server that could not read what the model wrote (llama.cpp with gpt-oss: HTTP 500 "The model produced
# output that does not match the expected peg-native format"; a tool call it could not parse): no outage, the same
# request fails the same way: said at once, for the agent to ask again with a note
MODEL_OUTPUT_UNREAD = re.compile(r"does not match the expected|expected [\w-]+ format|peg-native|failed to parse|"
                                 r"parse tool call|could not parse|tool call arguments|invalid tool call", re.I)


class LLMError(Exception):
    pass


# --------------------------------------------------------------------------- #
# (0.10.7) the LLM's profile: what its server does, found by a few small calls of made-up text (the Test button,
# `superset supagent test-llm --profile`, the nightly learning when none is known or it is a week old) and by the
# answers themselves (a field refused, a reasoning seen), kept in supagent_meta for every process (the web server's
# workers, the Celery workers): each adapts from its first call (room to reason, the tool_choice and the fields the
# server takes) instead of learning it again by failing once. Any OpenAI-compatible server and model: Qwen, gpt-oss,
# Llama, Mistral, DeepSeek...
# --------------------------------------------------------------------------- #
PROFILE_KEY = "llm_profile"
DOWN_S = 600.0                   # background work tries a server found dead once per call, without retries, this long
_DOWN: dict[str, float] = {}     # base URL -> when it was last found not reachable (this process)
PROBE_CALL_S = 120.0             # one call of the learning's probe at most, its retries included
PROFILE_DAYS = 7                 # probed again by the nightly learning after this many days
PROFILE_READ_S = 60.0            # a process reads the stored profile again at most this often
_PROFILE: dict[str, Any] = {"read_at": {}, "value": None}
FAMILIES = (("gpt-oss", r"gpt-oss"), ("qwen", r"qwen|qwq"), ("deepseek", r"deepseek"), ("llama", r"llama"),
            ("mistral", r"mistral|mixtral|magistral|codestral|ministral"), ("gemma", r"gemma"), ("phi", r"\bphi"),
            ("granite", r"granite"), ("command", r"command-r|\bcohere"), ("glm", r"\bglm"),
            ("openai", r"\bgpt-[345]|(?<![\w-])o[134](?:-mini|-pro)?(?![\w-])"), ("claude", r"claude"))
PROFILE_FIELDS = ("reasons", "short_answer_empty", "reasoning_field", "reasoning_effort", "template_kwargs",
                  "tool_calls", "tool_choice_required", "tool_choice_none", "harmony_in_content", "typography",
                  "context")


def family_of(model: str) -> str:
    """The family of a model by its name (gpt-oss, qwen, llama, mistral...), "other" when none is known."""
    for name, rx in FAMILIES:
        if re.search(rx, model or "", re.I):
            return name
    return "other"


def stored_profile() -> dict | None:
    """The stored profile (supagent_meta), on a connection of its own (never the caller's transaction)."""
    try:
        from superset import db

        from supagent.models import Meta

        t = Meta.__table__
        with db.engine.connect() as conn:
            row = conn.execute(t.select().where(t.c.key == PROFILE_KEY)).first()
        value = json.loads(row.value) if row is not None and row.value else None
    except Exception:  # pylint: disable=broad-except   (no database here, or no row yet)
        return None
    _PROFILE["value"] = value
    return value


def save_profile(prof: dict) -> None:
    try:
        from superset import db

        from supagent.models import Meta

        t = Meta.__table__
        with db.engine.begin() as conn:
            conn.execute(t.delete().where(t.c.key == PROFILE_KEY))
            conn.execute(t.insert().values(key=PROFILE_KEY, value=json.dumps(prof, default=str)))
        _PROFILE["value"] = prof
    except Exception as ex:  # pylint: disable=broad-except   (the next call learns it again)
        log.debug("supagent: the LLM profile not kept: %s", ex)


def apply_profile(prof: dict) -> None:
    """A stored profile in this process's tables (what this process learned by itself is kept)."""
    base = str(prof.get("base") or "")
    for table, field in ((_CHOICE, "tool_choice_required"), (_NONE, "tool_choice_none"),
                         (_EFFORT, "reasoning_effort"), (_TEMPLATE_KWARGS, "template_kwargs"), (_FORMS, "json_schema")):
        if isinstance(prof.get(field), bool) and base not in table:
            table[base] = prof[field]
    if prof.get("reasons") and not prof.get("thinking"):
        _REASONING[f"{base}|{prof.get('model') or ''}"] = True


def adapt(base: str, model: str) -> None:
    """The stored profile of this server and model applied in this process (read at most every PROFILE_READ_S)."""
    key = f"{base}|{model or ''}"
    now = time.time()
    if now - _PROFILE["read_at"].get(key, 0.0) < PROFILE_READ_S:
        return
    _PROFILE["read_at"][key] = now
    prof = stored_profile()
    if prof and prof.get("base") == base and (not model or prof.get("model") == model):
        apply_profile(prof)


def _learned(base: str, model: str, field: str, value: Any) -> None:
    """A fact an answer taught (a field refused, a reasoning seen) kept in the stored profile, for the other processes
    (written only when it changes it)."""
    prof = _PROFILE["value"] if _PROFILE["value"] is not None else stored_profile()
    if prof and (prof.get("base") != base or prof.get("model") != model):
        prof = None                                    # another server or model: this one's profile starts
    prof = dict(prof or {"base": base, "model": model, "family": family_of(model), "source": "answers"})
    if prof.get(field) == value:
        return
    prof[field] = value
    prof["learned_at"] = datetime.datetime.utcnow().isoformat(timespec="seconds")
    save_profile(prof)


def profile_said(prof: dict | None) -> list[str]:
    """What supagent does for this LLM, in words (the admin page, test-llm)."""
    if not prof:
        return ["not profiled yet: press Test the LLM (or run superset supagent test-llm --profile)"]
    out = [f"{prof.get('model')} ({prof.get('family') or family_of(str(prof.get('model') or ''))} family)"]
    if prof.get("reasons"):
        out.append(f"reasons before it answers: each call gets {REASONING_TOKENS} tokens more for it, no stop "
                   "strings, a cut empty answer asked again with more room")
    if prof.get("short_answer_empty"):
        out.append("a short answer came back empty without that room (its reasoning took the tokens)")
    if prof.get("reasoning_effort") is True and prof.get("reasons"):
        out.append("takes reasoning_effort: llm.reasoning_effort is sent when set (low, medium, high)")
    elif prof.get("reasoning_effort") is False:
        out.append("refuses reasoning_effort: not sent")
    if prof.get("tool_calls") is False:
        out.append("made no tool call when asked: the agent needs a model and server with tool calling")
    if prof.get("tool_choice_required") is False:
        out.append("refuses tool_choice \"required\": \"auto\" is sent, the agent's checks ask for the call")
    if prof.get("tool_choice_none") is False:
        out.append("refuses tool_choice \"none\": a closing answer is asked without the tools")
    if prof.get("json_schema") is False:
        out.append("does not write a JSON answer to a schema: the forms are asked as tool calls (slower)")
    if prof.get("template_kwargs") is False:
        out.append("refuses chat_template_kwargs: not sent")
    if prof.get("harmony_in_content"):
        out.append("its server leaves the harmony format in the text: supagent reads it (final channel, tool calls)")
    if prof.get("typography"):
        out.append("writes non-breaking hyphens or narrow spaces in names: made plain before any use")
    if len(out) == 1:
        out.append("nothing to adapt: it answers, calls tools and takes every field as asked")
    if prof.get("context"):
        out.append(f"context: {int(prof['context']):,} tokens" + (" (small for long investigations: 32k or more "
                                                                     "advised)" if int(prof["context"]) < 32768 else ""))
    try:                                                   # (0.10.9.1) what the agent fills of it
        from supagent.budget import described

        out.append("context profile: " + described())
    except Exception:  # pylint: disable=broad-except   (outside an app: no settings)
        pass
    return out


def _json_at(text: str, at: int) -> Any:
    """The JSON object that begins at or after `at` in `text`, or None."""
    start = text.find("{", at)
    if start < 0:
        return None
    try:
        return json.JSONDecoder().raw_decode(text[start:])[0]
    except ValueError:
        return None


def harmony_read(msg: dict) -> dict:
    """(0.10.7) An answer of gpt-oss whose server did not read its harmony format: the final channel as the content
    (the analysis left out), a tool call written in the commentary channel as a tool call. An answer without the
    format's markers comes back as it was (the word "analysis" alone is no marker)."""
    text = msg.get("content")
    if not isinstance(text, str) or not text:
        return msg
    joined = HARMONY_JOINED.search(text)
    call = HARMONY_CALL.search(text)
    if not (HARMONY_TOKEN.search(text) or joined or (call and re.search(r"\bcommentary\b", text[:call.start()]))):
        return msg
    out = dict(msg)
    if call and not msg.get("tool_calls"):
        args = _json_at(text, call.end())
        if isinstance(args, dict):
            out["tool_calls"] = [{"id": "harmony-0", "type": "function",
                                  "function": {"name": call.group(1), "arguments": json.dumps(args)}}]
            out["content"] = ""
            return out
    finals = HARMONY_FINAL.split(text)
    if len(finals) > 1:
        text = finals[-1]
    elif joined:
        text = text[joined.end():]
    out["content"] = HARMONY_TOKEN.sub("", text).strip()
    return out


# (0.10.11) a tool call the model wrote in its text in its chat template's own form, the server not having read it
# (llama.cpp and Qwen3.6: "<tool_call>\n<function=describe_data>\n<parameter=index>\nx\n</parameter>\n</function>\n
# </tool_call>" came back as the answer, and the user was shown it); or its JSON form ({"name": ..., "arguments": ...})
MARKUP_START = re.compile(r"<tool_call>|<function=[A-Za-z_]")
MARKUP_FUNCTION = re.compile(r"<function=([A-Za-z_][\w.-]*)>(.*?)</function>", re.S)
MARKUP_PARAMETER = re.compile(r"<parameter=([A-Za-z_][\w.-]*)>\n?(.*?)\n?</parameter>", re.S)
MARKUP_JSON = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)


def markup_read(msg: dict, tools: list[dict] | None) -> dict:
    """(0.10.11) An answer whose text holds whole tool calls written in the model's template (the server did not read
    them): those calls, when every one names a tool offered, as tool calls, the text before them as the content.
    Anything else comes back as it was: no tool offered, a name not offered, a call cut before its end."""
    text = msg.get("content")
    if not tools or msg.get("tool_calls") or not isinstance(text, str):
        return msg
    start = MARKUP_START.search(text)
    if not start:
        return msg
    offered = {(t.get("function") or {}).get("name"): ((t.get("function") or {}).get("parameters") or {})
               .get("properties") or {} for t in tools}
    rest = text[start.start():]
    found: list[tuple[str, dict]] = []
    for name, body in MARKUP_FUNCTION.findall(rest):
        if name not in offered:
            return msg
        args: dict[str, Any] = {}
        for key, value in MARKUP_PARAMETER.findall(body):
            kind = (offered[name].get(key) or {}).get("type")
            if kind and kind != "string":          # a number, a list, an object: written as JSON
                try:
                    args[key] = json.loads(value)
                    continue
                except ValueError:
                    pass
            args[key] = value
        found.append((name, args))
    if not found:
        for raw in MARKUP_JSON.findall(rest):
            try:
                call = json.loads(raw)
            except ValueError:
                return msg
            args = call.get("arguments") if isinstance(call, dict) else None
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    return msg
            if not isinstance(call, dict) or call.get("name") not in offered or not isinstance(args, dict):
                return msg
            found.append((call["name"], args))
    if not found:
        return msg                                     # a call cut before its end: left as it was
    out = dict(msg)
    out["content"] = text[:start.start()].strip()
    out["tool_calls"] = [{"id": f"markup-{i}", "type": "function",
                          "function": {"name": name, "arguments": json.dumps(args)}}
                         for i, (name, args) in enumerate(found)]
    log.info("supagent: a tool call written as text read as a call: %s", ", ".join(n for n, _ in found))
    return out


# (0.10.7) the typography of gpt-oss: names written with a non-breaking hyphen ("orders\u2011db"), numbers with a narrow
# no-break space, quotes curled: a name that matches nothing (in a query's value, in the checks that compare the
# answer with what the tools gave, in what the user copies); quotes are left as written
PLAIN_TEXT = str.maketrans({"\u2010": "-", "\u2011": "-", "\u202f": " ", "\u00a0": " "})
PLAIN_ARGS = PLAIN_TEXT      # (curled quotes kept: "l\u2019\u00e9quipe" is a value of its own in some data)


def _plain(value: Any) -> Any:
    if isinstance(value, str):
        return value.translate(PLAIN_ARGS)
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


def plain_typography(msg: dict) -> dict:
    """(0.10.7) An answer's hyphens and spaces as the data writes them, and a tool call's arguments: plain hyphens and
    spaces. Dashes and quotes are left as the model wrote them (a typographic apostrophe can be part of a value)."""
    out = msg
    text = msg.get("content")
    if isinstance(text, str) and text != text.translate(PLAIN_TEXT):
        out = {**out, "content": text.translate(PLAIN_TEXT)}
    calls = msg.get("tool_calls")
    if calls:
        fixed = []
        for c in calls:
            fn = (c or {}).get("function") or {}
            args = fn.get("arguments")
            if isinstance(args, str) and args:
                try:                                     # (escaped or not in the JSON: read, then written again)
                    read = json.loads(args)
                    plain = _plain(read)
                    new = json.dumps(plain) if plain != read else args
                except ValueError:
                    new = args.translate(PLAIN_ARGS)
                if new != args:
                    c = {**c, "function": {**fn, "arguments": new}}
            fixed.append(c)
        out = {**out, "tool_calls": fixed}
    return out


def reasoned(data: dict, msg: dict) -> bool:
    """The answer shows that the model reasoned before it (a field for the reasoning, or reasoning tokens counted)."""
    details = ((data.get("usage") or {}).get("completion_tokens_details") or {})
    return bool(msg.get("reasoning_content") or msg.get("reasoning") or (details.get("reasoning_tokens") or 0) > 0)


class EmptyAnswer(LLMError):
    """The LLM answered nothing (no text, no tool call), even when asked again."""


log = logging.getLogger(__name__)
EMPTY_RETRIES = 2                # an empty answer is asked again this many times (the same request)
_BACKGROUND = threading.local()
_TASK: contextvars.ContextVar[dict | None] = contextvars.ContextVar("supagent_llm_task", default=None)


@contextmanager
def llm_task(task: str, user_id: int | None = None, message_id: int | None = None,
             run_id: int | None = None) -> Iterator[None]:
    """What the LLM calls made inside are for (the admins' usage page): an answer (for a person), the
    daily learning, the Context, the memory... The innermost wins."""
    token = _TASK.set({"task": task, "user_id": user_id, "message_id": message_id, "run_id": run_id})
    try:
        yield
    finally:
        _TASK.reset(token)


def _record(model: str, usage: dict[str, Any] | None, seconds: float, tools: int, error: str | None) -> None:
    """One row of supagent_llm_call, on its own connection (never in the caller's transaction); a
    failure to write it never fails the call."""
    try:
        from superset import db

        from supagent.models import LLMCall

        who = _TASK.get() or {"task": "background" if getattr(_BACKGROUND, "on", False) else "other"}
        u = usage or {}
        with db.engine.begin() as conn:
            conn.execute(LLMCall.__table__.insert().values(
                at=datetime.datetime.utcnow(), task=who.get("task"), user_id=who.get("user_id"),
                message_id=who.get("message_id"), run_id=who.get("run_id"), model=(model or "")[:128],
                prompt_tokens=int(u.get("prompt_tokens") or 0), completion_tokens=int(u.get("completion_tokens") or 0),
                cached_tokens=int(u.get("cached_tokens") or 0), seconds=round(seconds, 2), tools=tools,
                ok=error is None, error=(error or None) and error[:300]))
    except Exception as ex:  # pylint: disable=broad-except
        log.debug("supagent: LLM call not recorded: %s", ex)


@contextmanager
def background() -> Iterator[None]:
    """LLM calls made inside wait while answers are being computed (daily learning, learned
    answers, memory from a Helpful): the people waiting for an answer are served first."""
    before = getattr(_BACKGROUND, "on", False)
    _BACKGROUND.on = True
    try:
        yield
    finally:
        _BACKGROUND.on = before


def _usage(body: dict, seconds: float) -> dict[str, Any]:
    """Seconds and tokens of one call (OpenAI usage; llama.cpp timings: prompt tokens processed,
    the rest came from its prompt cache; vLLM / OpenAI: prompt_tokens_details.cached_tokens)."""
    usage = body.get("usage") or {}
    timings = body.get("timings") or {}
    prompt = int(usage.get("prompt_tokens") or 0)
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    if cached is None and timings.get("prompt_n") is not None and prompt:
        cached = max(0, prompt - int(timings["prompt_n"]))
    return {"calls": 1, "seconds": round(seconds, 2), "prompt_tokens": prompt,
            "completion_tokens": int(usage.get("completion_tokens") or 0), "cached_tokens": int(cached or 0)}


def add_usage(total: dict[str, Any], one: dict[str, Any] | None) -> dict[str, Any]:
    for k, v in (one or {}).items():
        total[k] = round(total.get(k, 0) + v, 2) if isinstance(v, float) else total.get(k, 0) + v
    return total


PROBE_CACHE_SECONDS = 60.0                 # (0.12.1) how long a probe's answer stands
_PROBES: dict[str, tuple[float, tuple[bool, str]]] = {}
_PROBE_LOCK = threading.Lock()


@dataclass
class LLMConfig:
    base_url: str
    model: str = ""
    auth: str = "none"
    token: str = ""
    token_url: str = ""
    consumer_key: str = ""
    consumer_secret: str = ""
    cert_path: str = ""
    key_path: str = ""
    scope: str = ""
    renew_before: int = 60
    ca_bundle: str = ""
    verify_tls: bool = True
    timeout: int = 900
    temperature: float = 0.2
    thinking: bool = False
    extra_headers: dict | None = None
    reasoning_effort: str = ""

    @classmethod
    def from_settings(cls) -> "LLMConfig":
        from supagent import settings as st

        return cls(base_url=st.get("llm.base_url"), model=st.get("llm.model"), auth=st.get("llm.auth"),
                   token=st.get("llm.token"), token_url=st.get("llm.middleware.token_url"),
                   consumer_key=st.get("llm.middleware.consumer_key"),
                   consumer_secret=st.get("llm.middleware.consumer_secret"),
                   cert_path=st.get("llm.middleware.cert_path"), key_path=st.get("llm.middleware.key_path"),
                   scope=st.get("llm.middleware.scope"), renew_before=st.get("llm.middleware.renew_before"),
                   ca_bundle=st.get("llm.ca_bundle"), verify_tls=st.get("llm.verify_tls"),
                   timeout=st.get("llm.timeout"), temperature=st.get("llm.temperature"),
                   thinking=st.get("llm.thinking"), extra_headers=st.get("llm.extra_headers") or {},
                   reasoning_effort=st.get("llm.reasoning_effort") or "")

    def verify(self) -> Any:
        if not self.verify_tls:
            return False
        return self.ca_bundle or True


# --------------------------------------------------------------------------- #
# middleware tokens: one per configuration, shared by the threads of a process
# --------------------------------------------------------------------------- #
_TOKENS: dict[str, tuple[str, float]] = {}
_TOKEN_LOCK = threading.Lock()


def _token_key(cfg: LLMConfig) -> str:
    raw = "\0".join([cfg.token_url, cfg.consumer_key, cfg.consumer_secret, cfg.cert_path, cfg.key_path, cfg.scope])
    return hashlib.sha256(raw.encode()).hexdigest()


def middleware_token(cfg: LLMConfig, force: bool = False, timeout: float | None = None) -> str:
    """A valid access token from the middleware (cached until it is about to expire). (0.12.1) timeout: the most
    seconds it may take (the probe's llm.probe_seconds: waiting for the lock and the token call), else 60 s a call."""
    key = _token_key(cfg)
    t0 = time.monotonic()
    if not _TOKEN_LOCK.acquire(timeout=-1 if timeout is None else max(0.0, timeout)):   # (-1: as long as it takes)
        raise LLMError(f"middleware {cfg.token_url}: no token within {timeout:g} s (another request is getting one)")
    try:
        cached = _TOKENS.get(key)
        if cached and not force and cached[1] > time.time():
            return cached[0]
        if not cfg.token_url:
            raise LLMError("llm.auth is middleware but llm.middleware.token_url is empty")
        data = {"grant_type": "client_credentials"}
        if cfg.scope:
            data["scope"] = cfg.scope
        cert = (cfg.cert_path, cfg.key_path) if cfg.cert_path else None
        try:
            r = requests.post(cfg.token_url, data=data, auth=(cfg.consumer_key, cfg.consumer_secret), cert=cert,
                              verify=cfg.verify(),
                              timeout=60 if timeout is None else max(0.1, timeout - (time.monotonic() - t0)),
                              headers={"Content-Type": "application/x-www-form-urlencoded"})
        except requests.exceptions.SSLError as ex:
            raise LLMError(f"middleware {cfg.token_url}: TLS refused ({ex}); check llm.middleware.cert_path / "
                           "key_path (client certificate) and llm.ca_bundle") from ex
        except requests.exceptions.RequestException as ex:
            raise LLMError(f"middleware {cfg.token_url} not reachable: {ex}") from ex
        if r.status_code != 200:
            raise LLMError(f"middleware {cfg.token_url} refused the token request (HTTP {r.status_code}): "
                           f"{r.text[:300]}; check the consumer key / secret and the certificate")
        try:
            body = r.json()
        except ValueError as ex:
            raise LLMError(f"middleware answer is not JSON: {r.text[:200]}") from ex
        token = body.get("access_token")
        if not isinstance(token, str) or not token:
            raise LLMError("middleware answer without access_token")
        expires_in = _seconds(body.get("expires_in"))
        margin = min(float(cfg.renew_before), expires_in / 2)
        _TOKENS[key] = (token, time.time() + expires_in - margin)
        return token
    finally:
        _TOKEN_LOCK.release()


DEFAULT_TOKEN_SECONDS = 300.0


def _seconds(value: Any) -> float:
    """expires_in as a number or a numeric string ("3599", as some gateways send it); missing or
    unreadable: DEFAULT_TOKEN_SECONDS (a 401 renews the token anyway)."""
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return DEFAULT_TOKEN_SECONDS
    return seconds if seconds > 0 else DEFAULT_TOKEN_SECONDS


def auth_headers(cfg: LLMConfig, force: bool = False, timeout: float | None = None) -> dict[str, str]:
    if cfg.auth == "token":
        if not cfg.token:
            raise LLMError("llm.auth is token but llm.token is empty")
        return {"Authorization": f"Bearer {cfg.token}"}
    if cfg.auth == "middleware":
        return {"Authorization": f"Bearer {middleware_token(cfg, force=force, timeout=timeout)}"}
    return {}


def reachable(base_url: str | None = None, timeout: float | None = None) -> tuple[bool, str]:
    """(0.12.1) Is the LLM server there? One GET <base>/models with the LLM's authentication and no retries (the
    client's own retries cost minutes on a host that is down), within llm.probe_seconds. (True, "") on an HTTP status
    below 500, else (False, why). Cached per base URL for PROBE_CACHE_SECONDS."""
    from supagent import settings as st

    cfg = LLMConfig.from_settings()
    base = (base_url if base_url is not None else cfg.base_url or "").rstrip("/")
    if not base:
        return False, "llm.base_url is not set"
    now = time.monotonic()
    with _PROBE_LOCK:
        hit = _PROBES.get(base)
        if hit and now - hit[0] < PROBE_CACHE_SECONDS:
            return hit[1]
    wait = float(timeout if timeout is not None else (st.get("llm.probe_seconds") or 5))
    began = time.monotonic()
    try:                                           # (0.12.1) the middleware's token call within the same time
        headers = {**(cfg.extra_headers or {}), **auth_headers(cfg, timeout=wait)}
        r = requests.get(f"{base}/models", headers=headers, timeout=max(0.1, wait - (time.monotonic() - began)),
                         verify=cfg.verify())
        got = (True, "") if r.status_code < 500 else (False, f"HTTP {r.status_code} from {base}/models")
    except Exception as ex:  # pylint: disable=broad-except   (any failure: not reachable)
        got = (False, (str(ex) or type(ex).__name__)[:200])
    with _PROBE_LOCK:
        _PROBES[base] = (time.monotonic(), got)
    return got


class LLM:
    def __init__(self, cfg: LLMConfig | None = None) -> None:
        self.cfg = cfg or LLMConfig.from_settings()
        if not self.cfg.base_url:
            raise LLMError("the LLM is not configured: set llm.base_url (AI agent settings)")
        self.base = self.cfg.base_url.rstrip("/")
        self.session = requests.Session()
        self._model = self.cfg.model
        self.last_usage: dict[str, Any] | None = None     # seconds and tokens of the last chat()
        adapt(self.base, self.cfg.model)                 # (0.10.7) what the server was found to do, from the start

    def _request(self, method: str, path: str, **kw: Any) -> requests.Response:
        renewed = False
        t0 = time.time()

        def in_time(delay: float) -> bool:              # (0.11.0) a retry only within the call's time (llm.timeout,
            limit = float(self.cfg.timeout or 0)        # or the shorter one of bounded()); no timeout: as before
            return not limit or time.time() - t0 + delay < limit

        for attempt in range(len(RETRY_DELAYS) + 1):
            headers = {"Content-Type": "application/json", **(self.cfg.extra_headers or {}),
                       **auth_headers(self.cfg, force=renewed)}
            try:
                r = self.session.request(method, self.base + path, headers=headers, verify=self.cfg.verify(),
                                         timeout=self.cfg.timeout, **kw)
            except requests.exceptions.SSLError as ex:
                raise LLMError(f"LLM {self.base}: TLS refused ({ex}); check llm.ca_bundle") from ex
            except requests.exceptions.ReadTimeout as ex:    # it has the question and did not answer in time: asking
                raise LLMError(f"LLM {self.base}: no answer within {self.cfg.timeout} s") from ex   # again doubles it
            except requests.exceptions.RequestException as ex:
                # (0.14.0) each step of a learning waited three minutes for the same dead server: once is enough. An
                # answer someone waits for keeps its retries.
                known = getattr(_BACKGROUND, "on", False) and time.time() - _DOWN.get(self.base, 0.0) < DOWN_S
                if not known and attempt < len(RETRY_DELAYS) and in_time(RETRY_DELAYS[attempt]):
                    time.sleep(RETRY_DELAYS[attempt])
                    continue
                _DOWN[self.base] = time.time()
                raise LLMError(f"LLM {self.base} not reachable: {ex}") from ex
            _DOWN.pop(self.base, None)
            if r.status_code == 401 and self.cfg.auth == "middleware" and not renewed:
                renewed = True                   # the token expired early or was revoked: once more
                continue
            if r.status_code in RETRY_STATUS and attempt < len(RETRY_DELAYS) and in_time(RETRY_DELAYS[attempt]) and \
                    not (r.status_code == 500 and MODEL_OUTPUT_UNREAD.search(r.text[:1000])):
                time.sleep(RETRY_DELAYS[attempt])
                continue
            if r.status_code in (401, 403):
                raise LLMError(f"LLM {self.base} refused the call (HTTP {r.status_code}): {r.text[:200]}; "
                               "check llm.auth and its token / middleware settings")
            if r.status_code >= 400:
                raise LLMError(f"LLM {self.base}{path}: HTTP {r.status_code}: {r.text[:300]}")
            return r
        raise LLMError(f"LLM {self.base}{path}: no answer")

    @property
    def model(self) -> str:
        if not self._model:
            data = self._request("GET", "/models").json().get("data") or []
            if not data:
                raise LLMError("the LLM server lists no model: set llm.model")
            self._model = data[0]["id"]
        return self._model

    def form(self, messages: list[dict], tool: list[dict], max_tokens: int, example: str = "") -> dict:
        """(0.18.0) A form filled in, and nothing written before it: the parameters of the tool as the schema of a JSON answer. Asked as a
        tool call, a local model first explains its choice (measured: 195 tokens, for 65 of form; 10 s for 4). A server that refuses the
        schema or does not follow it, and a model that reasons first: the tool call, as before. `example`: a form filled in (the schema holds the
        answer to its shape, the model does not read it)."""
        spec = tool[0]["function"]
        if _FORMS.get(self.base, True) and not self.reasons():
            try:
                first = {**messages[0], "content": f"{messages[0]['content']}\nThe form is JSON on one line, without spaces, like {example}"} if example else messages[0]
                msg = self.chat([first, *messages[1:]], max_tokens=max_tokens, answer={"type": "json_schema", "json_schema": {"name": spec["name"], "schema": spec["parameters"]}})
                if str(msg.get("content") or "").lstrip().startswith(("{", "```")):
                    return msg
                said = "it did not follow the schema"
            except LLMError as ex:
                said = str(ex)
                if not re.search(r"HTTP (400|404|415|422|500|501)", said) or CONTEXT_ERROR.search(said):
                    raise
            log.info("supagent: the LLM %s fills in no JSON form (%s): asked as a tool call", self.model, said[:200])
            _FORMS[self.base] = False
            _learned(self.base, self.model, "json_schema", False)
        return self.chat(messages, tools=tool, max_tokens=max_tokens, tool_choice="required")

    def chat(self, messages: list[dict], tools: list[dict] | None = None, max_tokens: int | None = None,
             tool_choice: str | None = None, stop: list[str] | None = None, answer: dict | None = None) -> dict:
        """One chat completion; returns the assistant message (content and/or tool_calls). An empty
        answer (seen with local models, often right after a big tool result) is asked again
        EMPTY_RETRIES times before EmptyAnswer. Inside background(), waits first while answers
        are being computed. tool_choice "required": the model must call a tool (a server that refuses it
        is asked again with "auto")."""
        if getattr(_BACKGROUND, "on", False):
            try:
                from supagent.priority import wait_for_answers

                wait_for_answers()
            except Exception:  # pylint: disable=broad-except   (never blocks the work)
                pass
        body: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": self.cfg.temperature}
        reasoning = self.reasons()
        effort = str(getattr(self.cfg, "reasoning_effort", "") or "")
        if effort and _EFFORT.get(self.base, True):
            body["reasoning_effort"] = effort           # (0.10.7) gpt-oss: low, medium, high
        if tools and tool_choice == "none" and not _NONE.get(self.base, True):
            tools = None                                # (a server without "none": the tools left out instead)
        if tools:
            body["tools"] = tools
            if tool_choice == "none":                   # (0.10.7) the tools declared, none to call: a text answer
                body["tool_choice"] = "none"
            else:
                body["tool_choice"] = tool_choice if tool_choice in ("auto", "required") and \
                    _CHOICE.get(self.base, True) else "auto"
        if answer:
            body["response_format"] = answer
        if max_tokens:                                  # (0.10.7) a model that reasons first: its reasoning counts
            body["max_tokens"] = max_tokens + (REASONING_TOKENS if reasoning else 0)
        if stop and not reasoning:                      # (a stop string met in the reasoning would cut it: none)
            body["stop"] = list(stop)                   # (0.10.7) a step without tools ends where a tool call begins
        if not self.cfg.thinking and _TEMPLATE_KWARGS.get(self.base, True):
            body["chat_template_kwargs"] = {"enable_thinking": False}   # Qwen3 and the like: no reasoning
        self.last_usage = self.last_finish = None
        for _attempt in range(EMPTY_RETRIES + 1):
            t0 = time.time()
            try:
                r = None
                while r is None:                                 # (0.14.2) each refused field in turn: a gateway that refused
                    try:                                         # two of them failed the first question
                        r = self._request("POST", "/chat/completions", data=json.dumps(body))
                    except LLMError as ex:
                        said = str(ex)
                        if not re.search(r"HTTP (400|422)", said) or CONTEXT_ERROR.search(said):
                            raise                                    # (a context too long is no refused field)
                        if body.get("tool_choice") == "required" and re.search(r"tool.?choice|required", said, re.I):
                            _CHOICE[self.base] = False               # a server that only knows "auto"
                            _learned(self.base, self.model, "tool_choice_required", False)
                            body["tool_choice"] = "auto"
                        elif body.get("tool_choice") == "none" and re.search(r"tool.?choice|none", said, re.I):
                            _NONE[self.base] = False                 # a server without "none": no tools then
                            _learned(self.base, self.model, "tool_choice_none", False)
                            body.pop("tool_choice")
                            body.pop("tools", None)
                        elif "reasoning_effort" in body and re.search(r"reasoning.?effort", said, re.I):
                            _EFFORT[self.base] = False               # a server or gateway without it
                            _learned(self.base, self.model, "reasoning_effort", False)
                            body.pop("reasoning_effort")
                        elif "chat_template_kwargs" in body and re.search(
                                r"chat.?template|template.?kwargs|unknown|unrecogni[sz]ed|extra.?(?:field|input|argument|param)"
                                r"|additional.?propert|not (?:permitted|allowed)", said, re.I):   # (0.11.0) only when the
                            _TEMPLATE_KWARGS[self.base] = False      # error says so: a gateway that refuses unknown fields
                            _learned(self.base, self.model, "template_kwargs", False)
                            body.pop("chat_template_kwargs")
                        else:
                            raise
                try:
                    data = r.json()
                    msg = data["choices"][0]["message"]
                except (ValueError, KeyError, IndexError, TypeError) as ex:
                    raise LLMError(f"unexpected LLM answer: {r.text[:300]}") from ex
            except LLMError as ex:
                _record(body.get("model") or "", None, time.time() - t0, len(tools or []), str(ex))
                raise
            one = _usage(data, time.time() - t0)
            _record(body.get("model") or "", one, time.time() - t0, len(tools or []), None)
            self.last_usage = add_usage(self.last_usage or {}, one)
            self.last_finish = (data["choices"][0] or {}).get("finish_reason")    # "length": cut by max_tokens
            msg = plain_typography(markup_read(harmony_read(msg), None if tool_choice == "none" else tools))
            if reasoned(data, msg) and not _REASONING.get(self._key()):
                _REASONING[self._key()] = True           # (0.10.7) the next calls give its reasoning room
                if not self.cfg.thinking:                # (a model that reasons with thinking off: kept for all)
                    _learned(self.base, self.model, "reasons", True)
                log.info("supagent: the LLM %s reasons before it answers: its calls get %d tokens more", self.model,
                         REASONING_TOKENS)
            text = re.sub(r"<think>.*?</think>", "", msg.get("content") or "", flags=re.S)
            if text.strip() or msg.get("tool_calls"):
                return msg
            if self.last_finish == "length" and body.get("max_tokens"):   # (0.10.7) the reasoning took the answer's
                _REASONING[self._key()] = True                             # tokens: again, with room for both
                body["max_tokens"] = int(body["max_tokens"]) + 2 * REASONING_TOKENS
                body.pop("stop", None)
        raise EmptyAnswer("the LLM returned an empty answer")

    def _key(self) -> str:
        return f"{self.base}|{self.model}"

    def reasons(self) -> bool:
        """(0.10.7) Whether this model reasons before each answer, its reasoning counted in max_tokens: llm.thinking
        on, a known reasoning model by its name (gpt-oss ...), or its answers seen reasoning."""
        return bool(_REASONING.get(self._key()) or getattr(self.cfg, "thinking", False) or
                    REASONS_BY_NAME.search(self.model or ""))

    def _raw(self, body: dict) -> tuple[dict, float]:
        body = {"model": self.model, "temperature": 0, **body}
        if body.get("max_tokens") and self.reasons():   # (0.10.7) the probes of a reasoning model: room to reason
            body["max_tokens"] = int(body["max_tokens"]) + REASONING_TOKENS
        t0 = time.time()
        r = self._request("POST", "/chat/completions", data=json.dumps(body))
        return r.json(), round(time.time() - t0, 2)

    def profile(self) -> dict:
        """What this LLM server is like for the agent (superset supagent test-llm --profile): an
        answer without and with thinking, a tool call, and whether its prompt cache keeps a shared
        beginning of the prompt (the agent's instructions and tools are the same from one question
        to the next: the cache saves their processing on every question)."""
        out: dict[str, Any] = {"model": self.model}
        ask = [{"role": "user", "content": "Reply with the single word OK."}]
        no_think = {"chat_template_kwargs": {"enable_thinking": False}} if _TEMPLATE_KWARGS.get(self.base, True) else {}
        data, sec = self._raw({"messages": ask, "max_tokens": 16, **no_think})
        out["answer"] = {"seconds": sec, "text": ((data.get("choices") or [{}])[0].get("message") or {}).get(
            "content", "")[:40]}
        try:
            data, sec = self._raw({"messages": ask, "max_tokens": 1024, "chat_template_kwargs": {"enable_thinking": True}})
            msg = (data.get("choices") or [{}])[0].get("message") or {}
            out["thinking"] = {"seconds": sec, "completion_tokens": (data.get("usage") or {}).get("completion_tokens"),
                               "answered": bool(re.sub(r"<think>.*?</think>", "", msg.get("content") or "",
                                                       flags=re.S).strip())}
        except LLMError as ex:
            out["thinking"] = {"error": str(ex)[:200]}
        tool = {"type": "function", "function": {
            "name": "ticket_status", "description": "The status of a support ticket, by its number",
            "parameters": {"type": "object", "required": ["number"], "properties": {"number": {"type": "string"}}}}}
        try:
            data, sec = self._raw({"messages": [
                {"role": "system", "content": "Answer only from the tools: you know nothing about the tickets."},
                {"role": "user", "content": "What is the status of ticket 4711?"}],
                "tools": [tool], "tool_choice": "auto", "max_tokens": 200, **no_think})
            calls = ((data.get("choices") or [{}])[0].get("message") or {}).get("tool_calls") or []
            out["tool_calls"] = {"seconds": sec, "works": any((c.get("function") or {}).get("name") == "ticket_status"
                                                              for c in calls)}
        except LLMError as ex:
            out["tool_calls"] = {"error": str(ex)[:200]}
        shared = "\n".join(f"Rule {i}: the answer to question {i} is found in table t{i}, column c{i}, "
                            f"filtered on the day and grouped by application." for i in range(150))
        cache = []
        for q in ("Which table answers question 7?", "Which column answers question 12?"):
            data, sec = self._raw({"messages": [{"role": "system", "content": shared}, {"role": "user", "content": q}],
                                   "max_tokens": 1, **no_think})
            u = _usage(data, sec)
            cache.append({"seconds": sec, "prompt_tokens": u["prompt_tokens"], "cached_tokens": u["cached_tokens"]})
        out["prompt_cache"] = {"first": cache[0], "second": cache[1],
                               "works": cache[1]["cached_tokens"] >= 0.5 * max(1, cache[1]["prompt_tokens"])}
        return out

    def _probe_call(self, body: dict) -> tuple[dict, str | None]:
        """One call of the probe, sent as it is (no room added): (its answer, None) or ({}, the error the server gave).
        (0.14.0) A server that is not there, or does not answer in time, tells nothing of what it does: LLMError, and
        nothing is kept of the probe (it was, for a week, after twenty minutes of retries)."""
        try:
            r = self._request("POST", "/chat/completions", data=json.dumps({"model": self.model, "temperature": 0,
                                                                              **body}))
            return r.json(), None
        except (LLMError, ValueError) as ex:
            if isinstance(ex, LLMError) and not re.search(r"HTTP \d{3}", str(ex)):
                raise
            return {}, str(ex)[:300]

    def _context_size(self) -> int | None:
        """The model's context per request, when the server says it (vLLM: max_model_len in /models; llama.cpp: each
        slot's n_ctx in /slots, else /props). (0.10.9.1) A llama.cpp server of several slots may split its context
        between them: what one request may read is a slot's, which sets the agent's context profile."""
        try:
            root = re.sub(r"/v1/?$", "", self.base)
            slots = self.session.get(root + "/slots", headers={**(self.cfg.extra_headers or {}),
                                                              **auth_headers(self.cfg)},
                                     verify=self.cfg.verify(), timeout=20).json()
            per_slot = [int(x["n_ctx"]) for x in slots if isinstance(x, dict) and x.get("n_ctx")] \
                if isinstance(slots, list) else []
            if per_slot:
                return min(per_slot)
        except Exception:  # pylint: disable=broad-except   (not llama.cpp, or its slots endpoint is off)
            pass
        try:
            for m in self._request("GET", "/models").json().get("data") or []:
                if m.get("id") == self.model:
                    n = m.get("max_model_len") or (m.get("meta") or {}).get("n_ctx") or m.get("context_length")
                    if n:
                        return int(n)
        except (LLMError, ValueError, TypeError):
            pass
        try:
            root = re.sub(r"/v1/?$", "", self.base)
            props = self.session.get(root + "/props", headers={**(self.cfg.extra_headers or {}),
                                                              **auth_headers(self.cfg)},
                                     verify=self.cfg.verify(), timeout=20).json()
            n = (props.get("default_generation_settings") or {}).get("n_ctx") or props.get("n_ctx")
            return int(n) if n else None
        except Exception:  # pylint: disable=broad-except   (a server without it)
            return None

    def probe(self, save: bool = True) -> dict:
        """(0.10.7) What this server and model do, by a few small calls of made-up text (never the users' data): a
        short answer (does it reason first, its reasoning counted, and come back empty when short), reasoning_effort,
        chat_template_kwargs, a tool call with tool_choice auto, required and none, the typography of a name, the
        context size. Kept (supagent_meta) and applied in this process; the other processes read it."""
        model = self.model
        prof: dict[str, Any] = {"base": self.base, "model": model, "family": family_of(model), "source": "probe",
                                "at": datetime.datetime.utcnow().isoformat(timespec="seconds")}
        ask = [{"role": "user", "content": "Reply with the single word OK."}]
        # the calls as the agent makes them: thinking off for the models that have the switch (Qwen3...), so that
        # "reasons" means a model that reasons all the same (gpt-oss)
        no_think = {} if self.cfg.thinking else {"chat_template_kwargs": {"enable_thinking": False}}
        data, err = self._probe_call({"messages": ask, "max_tokens": 16, **no_think})
        prof["template_kwargs"] = not (no_think and err and re.search(r"HTTP (400|422)", err))
        if not prof["template_kwargs"]:
            no_think = {}
            data, err = self._probe_call({"messages": ask, "max_tokens": 16})
        msg = ((data.get("choices") or [{}])[0].get("message") or {}) if not err else {}
        text = str(msg.get("content") or "")
        prof["reasons"] = bool(reasoned(data, msg) or REASONS_BY_NAME.search(model or ""))
        prof["reasoning_field"] = "reasoning_content" if msg.get("reasoning_content") else \
            ("reasoning" if msg.get("reasoning") else "")
        prof["harmony_in_content"] = bool(HARMONY_TOKEN.search(text) or HARMONY_JOINED.search(text))
        prof["short_answer_empty"] = not err and not harmony_read(msg).get("content", "").strip() and \
            ((data.get("choices") or [{}])[0].get("finish_reason") == "length")
        room = REASONING_TOKENS if prof["reasons"] or prof["short_answer_empty"] else 0
        if prof["short_answer_empty"]:
            prof["reasons"] = True
        data, err = self._probe_call({"messages": ask, "max_tokens": 64 + room, "reasoning_effort": "low", **no_think})
        prof["reasoning_effort"] = not (err and re.search(r"HTTP (400|422)", err))
        tool = {"type": "function", "function": {
            "name": "ticket_status", "description": "The status of a support ticket, by its number",
            "parameters": {"type": "object", "required": ["number"], "properties": {"number": {"type": "string"}}}}}
        asked = [{"role": "system", "content": "Answer only from the tools: you know nothing about the tickets."},
                 {"role": "user", "content": "What is the status of ticket 4711?"}]

        def called(d: dict) -> bool:
            m = harmony_read((d.get("choices") or [{}])[0].get("message") or {})
            return any((c.get("function") or {}).get("name") == "ticket_status" for c in m.get("tool_calls") or [])

        data, err = self._probe_call({"messages": asked, "tools": [tool], "tool_choice": "auto",
                                      "max_tokens": 300 + room, **no_think})
        prof["tool_calls"] = None if err else called(data)
        data, err = self._probe_call({"messages": asked, "tools": [tool], "tool_choice": "required",
                                      "max_tokens": 300 + room, **no_think})
        prof["tool_choice_required"] = not (err and re.search(r"HTTP (400|422)", err))
        data, err = self._probe_call({"messages": asked, "tools": [tool], "tool_choice": "none",
                                      "max_tokens": 300 + room, **no_think})
        prof["tool_choice_none"] = not (err and re.search(r"HTTP (400|422)", err))
        data, err = self._probe_call({"messages": [{"role": "user", "content": (
            "Write exactly this line and nothing else: the server zq-node-17 and the database db-a1 hold 2 000 rows")}],
            "max_tokens": 120 + room, **no_think})
        said = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "") if not err else ""
        prof["typography"] = said != said.translate(PLAIN_TEXT)
        prof["context"] = self._context_size()
        prof["thinking"] = bool(self.cfg.thinking)      # what the calls were (a model with thinking on reasons)
        prof["said"] = profile_said(prof)
        if save:
            save_profile(prof)
        _PROFILE["read_at"].pop(f"{self.base}|{model}", None)
        for table in (_CHOICE, _NONE, _EFFORT, _TEMPLATE_KWARGS, _FORMS):
            table.pop(self.base, None)                   # what the probe found, over what this process had guessed
        apply_profile(prof)
        return prof

    def check(self) -> dict:
        """What `superset supagent test-llm` and the admin page's test button show."""
        t0 = time.time()
        out: dict[str, Any] = {"base_url": self.base, "auth": self.cfg.auth}
        if self.cfg.auth == "middleware":
            token = middleware_token(self.cfg)
            out["token"] = f"received ({len(token)} characters)"     # (0.11.1) nothing of it shown
        out["model"] = self.model
        msg = self.chat([{"role": "user", "content": "Reply with the single word OK."}], max_tokens=16)
        out["answer"] = (msg.get("content") or "").strip()[:80]
        out["seconds"] = round(time.time() - t0, 2)
        try:                                           # (0.10.7) what the server does, kept for every process
            out["profile"] = self.probe()
        except Exception as ex:  # pylint: disable=broad-except   (the test itself answered)
            out["profile"] = {"said": [f"not profiled: {type(ex).__name__}: {str(ex)[:200]}"]}
        return out


def ensure_profile() -> dict | None:
    """(0.10.7) The LLM profiled when none is known for its address and model, or it is PROFILE_DAYS old (the
    nightly learning calls it): what a new or upgraded server does is found before the users' questions meet it.
    (0.10.9.1) A profile made before the context window was read (0.10.8) is made again: the context profile needs
    it."""
    try:
        client = LLM()
        prof = stored_profile()
        fresh = prof and prof.get("source") == "probe" and prof.get("base") == client.base and \
            prof.get("model") == client.model and prof.get("at") and "context" in prof and \
            datetime.datetime.utcnow() - datetime.datetime.fromisoformat(str(prof["at"])) < \
            datetime.timedelta(days=PROFILE_DAYS)
        if fresh:
            return prof
        there, why = reachable(client.base)              # (0.14.0) one try of a few seconds: a dead server held the learning
        if not there:
            _DOWN[client.base] = time.time()
            raise LLMError(why)
        with bounded(client, PROBE_CALL_S):
            return client.probe()
    except Exception as ex:  # pylint: disable=broad-except   (the learning goes on without it)
        log.info("supagent: the LLM not profiled: %s", str(ex)[:300])
        return None


@contextmanager
def bounded(llm: Any, seconds: float):
    """The calls of this LLM bounded to `seconds` (never more than llm.timeout) while inside: a step that must be
    quick (the router, the governed plan) gives up sooner and the normal way answers. Test doubles: unchanged."""
    real = llm if hasattr(llm, "cfg") else getattr(getattr(llm, "agent", None), "llm", None)
    cfg = getattr(real, "cfg", None)
    if cfg is None or not getattr(cfg, "timeout", None):
        yield llm
        return
    before = cfg.timeout
    cfg.timeout = min(float(before), float(seconds))
    try:
        yield llm
    finally:
        cfg.timeout = before
