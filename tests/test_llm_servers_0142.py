"""The LLM's client against servers that behave differently (a small HTTP server answers what each test scripts): fields refused one
after another, answers that are no answer, tool calls written as text, a middleware that gives no token, what the profile says."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


@pytest.fixture()
def server(ctx, monkeypatch):
    """server.answer(path, body) -> (status, JSON or text); server.asked: what was sent."""
    from supagent import llm as L

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
            body = json.loads(raw) if raw.startswith("{") else raw
            http.asked.append((self.path, body))
            status, said = http.answer(self.path, body)
            data = (said if isinstance(said, str) else json.dumps(said)).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    http.asked, http.answer = [], lambda path, body: (200, said("OK"))
    http.url = f"http://127.0.0.1:{http.server_port}/v1"
    threading.Thread(target=http.serve_forever, args=(0.02,), daemon=True).start()
    kept = {}
    for name in ("_CHOICE", "_NONE", "_EFFORT", "_TEMPLATE_KWARGS", "_REASONING", "_TOKENS"):
        monkeypatch.setattr(L, name, {})
    monkeypatch.setattr(L, "RETRY_DELAYS", ())
    monkeypatch.setattr(L, "save_profile", lambda prof: (kept.update(prof), L._PROFILE.update(value=prof)))
    monkeypatch.setattr(L, "stored_profile", lambda: None)
    monkeypatch.setattr(L, "_PROFILE", {"read_at": {}, "value": None})
    http.kept = kept
    yield http
    http.shutdown()
    http.server_close()


def said(content, **more):
    return {"choices": [{"message": {"role": "assistant", "content": content, **more}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 2}}


def client(server, **kw):
    from supagent import llm as L

    return L.LLM(L.LLMConfig(base_url=server.url, model=kw.pop("model", "some-model"), **kw))


TOOL = {"type": "function", "function": {"name": "read", "parameters": {"type": "object", "properties": {"id": {"type": "string"}, "days": {"type": "integer"}, "about": {"type": "object"}}}}}
ASK = [{"role": "user", "content": "Which jobs failed?"}]


def test_each_refused_field_is_left_out_in_turn_and_remembered(server):
    """A gateway that knows neither tool_choice "required", nor reasoning_effort, nor chat_template_kwargs: the first question is
    answered all the same, and the next one sends none of them."""
    def answer(path, body):
        if body.get("tool_choice") == "required":
            return 400, "tool_choice must be auto"
        if "reasoning_effort" in body:
            return 422, "reasoning_effort: not supported"
        if "chat_template_kwargs" in body:
            return 400, "extra fields not permitted"
        return 200, said("Three.")

    server.answer = answer
    one = client(server, reasoning_effort="low")
    assert one.chat(ASK, tools=[TOOL], tool_choice="required")["content"] == "Three." and len(server.asked) == 4
    assert {k: server.kept[k] for k in ("tool_choice_required", "reasoning_effort", "template_kwargs")} == dict.fromkeys(("tool_choice_required", "reasoning_effort", "template_kwargs"), False)
    assert one.chat(ASK, tools=[TOOL], tool_choice="required", stop=["<tool_call>"])["content"] == "Three." and len(server.asked) == 5
    last = server.asked[-1][1]
    assert last["tool_choice"] == "auto" and last["stop"] == ["<tool_call>"] and not {"reasoning_effort", "chat_template_kwargs"} & set(last)


def test_a_server_without_none_is_asked_without_the_tools(server):
    server.answer = lambda path, body: (400, "tool_choice none is not supported") if body.get("tool_choice") == "none" else (200, said("Done."))
    one = client(server)
    assert one.chat(ASK, tools=[TOOL], tool_choice="none")["content"] == "Done." and "tools" not in server.asked[-1][1]
    server.asked.clear()
    assert one.chat(ASK, tools=[TOOL], tool_choice="none")["content"] == "Done." and len(server.asked) == 1 and "tools" not in server.asked[0][1]


@pytest.mark.parametrize("status, text, words", [(400, "the prompt is wrong", "HTTP 400"), (400, "maximum context length is 8192 tokens", "maximum context length"), (403, "no", "check llm.auth"), (500, "broken", "HTTP 500"),
                                                 (200, "<html>a proxy's page</html>", "unexpected LLM answer"), (200, '{"choices": []}', "unexpected LLM answer")])
def test_what_is_no_answer_says_what_came(server, status, text, words):
    from supagent.llm import LLMError

    server.answer = lambda path, body: (status, text)
    with pytest.raises(LLMError, match=words):
        client(server).chat(ASK)


def test_the_model_is_the_first_the_server_lists(server):
    from supagent.llm import LLMError

    server.answer = lambda path, body: (200, {"data": [{"id": "the-one"}]}) if path.endswith("/models") else (200, said("OK"))
    assert client(server, model="").model == "the-one"
    server.answer = lambda path, body: (200, {"data": []})
    with pytest.raises(LLMError, match="set llm.model"):
        client(server, model="").model  # noqa: B018


def test_background_work_goes_on_when_the_priority_cannot_be_read(server, monkeypatch):
    import supagent.priority as P
    from supagent.llm import background

    monkeypatch.setattr(P, "wait_for_answers", lambda *a: 1 / 0)
    with background():
        assert client(server).chat(ASK)["content"] == "OK"


@pytest.mark.parametrize("text, name, args", [
    ("I look.\n<tool_call>\n<function=read>\n<parameter=id>\nD12\n</parameter>\n<parameter=days>\n7\n</parameter>\n</function>\n</tool_call>", "read", {"id": "D12", "days": 7}),
    ("<function=read><parameter=days>seven</parameter></function>", "read", {"days": "seven"}),                       # not the number it should be: as written
    ('<tool_call>{"name": "read", "arguments": {"id": "D12"}}</tool_call>', "read", {"id": "D12"}),
    ('<tool_call>{"name": "read", "arguments": "{\\"id\\": \\"D12\\"}"}</tool_call>', "read", {"id": "D12"}),
    ('<tool_call>{"name": "read", "arguments": "not json"}</tool_call>', None, None), ('<tool_call>{"name": "delete", "arguments": {}}</tool_call>', None, None),
    ("<tool_call>{not json}</tool_call>", None, None), ("<function=delete></function>", None, None), ("<function=read><parameter=id>cut", None, None)])
def test_a_tool_call_written_as_text(text, name, args):
    from supagent.llm import markup_read

    msg = {"role": "assistant", "content": text}
    out = markup_read(msg, [TOOL])
    if name is None:
        assert out is msg
    else:
        call = out["tool_calls"][0]["function"]
        assert call["name"] == name and json.loads(call["arguments"]) == args and "<" not in out["content"]


def test_the_harmony_format_and_the_typography_read(server):
    from supagent.llm import _json_at, plain_typography

    assert _json_at("no object", 0) is None and _json_at("{cut", 0) is None and _json_at('x {"a": 1} y', 0) == {"a": 1}
    call = lambda args: {"content": "orders\u2011db", "tool_calls": [{"id": "1", "function": {"name": "read", "arguments": args}}]}  # noqa: E731
    out = plain_typography(call('{"id": ["orders\\u2011db", 3]}'))
    assert out["content"] == "orders-db" and json.loads(out["tool_calls"][0]["function"]["arguments"]) == {"id": ["orders-db", 3]}
    assert plain_typography(call('{"id": "orders\u2011db'))["tool_calls"][0]["function"]["arguments"] == '{"id": "orders-db'      # cut: still made plain


@pytest.mark.parametrize("answer, words", [((200, "<html>"), "not JSON"), ((200, {"token": "x"}), "without access_token"), ((200, {"access_token": ""}), "without access_token"), ((401, "bad secret"), "consumer key"),
                                           ((200, {"access_token": "abc", "expires_in": "3599"}), None)])
def test_a_middleware_that_gives_a_token_or_says_why_not(server, answer, words):
    from supagent import llm as L

    server.answer = lambda path, body: answer
    cfg = L.LLMConfig(base_url=server.url, auth="middleware", token_url=server.url + "/token", consumer_key="k", consumer_secret="s", scope="llm", verify_tls=False)
    assert cfg.verify() is False
    if words:
        with pytest.raises(L.LLMError, match=words):
            L.middleware_token(cfg)
    else:
        assert L.auth_headers(cfg) == {"Authorization": "Bearer abc"} and "scope=llm" in server.asked[-1][1]
        assert L.middleware_token(cfg) == "abc" and len(server.asked) == 1                       # kept until it expires


def test_a_token_that_another_request_is_getting_and_no_address(server, monkeypatch):
    from supagent import llm as L

    with L._TOKEN_LOCK, pytest.raises(L.LLMError, match="another request is getting one"):
        L.middleware_token(L.LLMConfig(base_url=server.url, auth="middleware", token_url=server.url), timeout=0.05)
    with pytest.raises(L.LLMError, match="llm.token is empty"):
        L.auth_headers(L.LLMConfig(base_url=server.url, auth="token"))
    assert L.reachable("") == (False, "llm.base_url is not set")


def test_what_supagent_does_for_a_server_in_words(ctx):
    from supagent.llm import profile_said

    assert "press Test the LLM" in profile_said(None)[0]
    every = " | ".join(profile_said({"model": "gpt-oss-20b", "reasons": True, "short_answer_empty": True, "reasoning_effort": True, "tool_calls": False, "tool_choice_required": False,
                                     "tool_choice_none": False, "template_kwargs": False, "harmony_in_content": True, "typography": True, "context": 16000}))
    for words in ("gpt-oss family", "reasons before it answers", "short answer came back empty", "takes reasoning_effort", "made no tool call", 'refuses tool_choice "required"', 'refuses tool_choice "none"',
                  "refuses chat_template_kwargs", "harmony format", "non-breaking hyphens", "16,000 tokens (small for long investigations"):
        assert words in every, words
    plain = " | ".join(profile_said({"model": "m", "reasoning_effort": False, "context": 64000}))
    assert "refuses reasoning_effort" in plain and "small for long" not in plain
    assert "nothing to adapt" in " ".join(profile_said({"model": "m"}))


def test_a_profile_starts_again_for_another_model(server):
    from supagent import llm as L

    L._PROFILE["value"] = {"base": "http://other/v1", "model": "old", "reasons": True}
    L._learned(server.url, "new", "template_kwargs", False)
    assert server.kept["model"] == "new" and "reasons" not in server.kept
    server.kept.clear()
    L._learned(server.url, "new", "template_kwargs", False)
    assert not server.kept                                                                    # known already: not written again


def test_the_profile_of_a_server_that_does_little(server):
    """The command line's profile and the probe: what fails is said, the rest is still found."""
    def answer(path, body):
        if path.endswith("/slots") or path.endswith("/props"):
            return 404, "no"
        if path.endswith("/models"):
            return 200, {"data": [{"id": "some-model"}]}
        if body.get("chat_template_kwargs", {}).get("enable_thinking") or body.get("tools"):
            return 400, "not supported here"
        if "chat_template_kwargs" in body:
            return 400, "unknown field"
        return 200, said("OK")

    server.answer = answer
    from supagent import llm as L

    one = client(server)
    L._TEMPLATE_KWARGS[one.base] = False
    out = one.profile()
    assert "HTTP 400" in out["thinking"]["error"] and "HTTP 400" in out["tool_calls"]["error"] and out["answer"]["text"] == "OK" and out["prompt_cache"]["works"] is False
    prof = one.probe(save=False)
    assert prof["template_kwargs"] is False and not prof.get("tool_calls") and one._context_size() is None
    server.answer = lambda path, body: (200, [{"n_ctx": 9000}, {"n_ctx": 8192}]) if path.endswith("/slots") else (404, "no")
    assert one._context_size() == 8192
    server.answer = lambda path, body: (200, {"data": [{"id": "some-model", "max_model_len": "32768"}]}) if path.endswith("/models") else (404, "no")
    assert one._context_size() == 32768
    L._REASONING[one._key()] = True
    server.asked.clear()
    server.answer = lambda path, body: (200, said("OK"))
    one._raw({"messages": ASK, "max_tokens": 16})
    assert server.asked[-1][1]["max_tokens"] == 16 + L.REASONING_TOKENS
