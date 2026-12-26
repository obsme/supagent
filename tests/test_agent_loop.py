"""The agent's loop with a scripted LLM: an identical call is not run twice, an empty LLM answer
is asked again and then falls back to the last result, an answer that announces a step without
taking it is sent back once, a claim that all is well while a check could not run is corrected,
and what the LLM calls took is counted. Also the LLM client (empty answers asked again, usage)
and the background LLM work that waits while answers are being computed."""

from __future__ import annotations

import itertools
import json

import pytest

from test_stop import _running  # noqa: F401

_IDS = itertools.count(1)


def call(name: str, args: dict | None = None) -> dict:
    return {"role": "assistant", "content": "",
            "tool_calls": [{"id": f"c{next(_IDS)}", "function": {"name": name, "arguments": json.dumps(args or {})}}]}


def say(text: str) -> dict:
    return {"role": "assistant", "content": text}


class ScriptedLLM:
    def __init__(self, replies: list) -> None:
        self.replies = list(replies)
        self.seen: list[list[dict]] = []
        self.last_usage = None

    def chat(self, messages, tools=None, max_tokens=None, tool_choice=None):
        self.seen.append([dict(m) for m in messages])
        self.caps = [*getattr(self, "caps", []), max_tokens]
        self.choices = [*getattr(self, "choices", []), tool_choice]
        reply = self.replies.pop(0)
        self.last_usage = {"calls": 1, "seconds": 2.0, "prompt_tokens": 1000, "completion_tokens": 20,
                           "cached_tokens": 800}
        if isinstance(reply, Exception):
            raise reply
        return reply


SQL_ROWS = json.dumps({"success": True, "columns": [{"name": "APP"}, {"name": "n"}],
                       "rows": [{"APP": "A", "n": 3}, {"APP": "B", "n": 2}], "row_count": 2})


def last_calls(m: dict) -> bool:
    """The message that says how many tool calls are left (its count filled in)."""
    return m["role"] == "user" and "left for this answer: write the answer for the user now" in str(m["content"])


class _Response:
    def __init__(self, body: dict) -> None:
        self.body, self.text = body, json.dumps(body)

    def json(self):
        return self.body


def _client(monkeypatch, bodies: list[dict]):
    from supagent import llm as L

    client = L.LLM(L.LLMConfig(base_url="http://llm.invalid/v1", model="m"))
    sent = []
    monkeypatch.setattr(client, "_request", lambda method, path, **kw: sent.append(kw) or _Response(bodies.pop(0)))
    return client, sent


def _reply(content: str = "", tool_calls=None, usage=None, timings=None) -> dict:
    return {"choices": [{"message": {"role": "assistant", "content": content, **({"tool_calls": tool_calls}
                                                                                  if tool_calls else {})}}],
            "usage": usage or {"prompt_tokens": 500, "completion_tokens": 5}, **({"timings": timings} if timings else {})}


def test_an_empty_llm_answer_is_asked_again(monkeypatch):
    from supagent import llm as L

    client, sent = _client(monkeypatch, [_reply(""), _reply("<think>hmm</think> "), _reply("Hello")])
    assert client.chat([{"role": "user", "content": "hi"}])["content"] == "Hello" and len(sent) == 3
    assert client.last_usage["calls"] == 3
    client, sent = _client(monkeypatch, [_reply("")] * (L.EMPTY_RETRIES + 1))
    with pytest.raises(L.EmptyAnswer):
        client.chat([{"role": "user", "content": "hi"}])


def test_the_prompt_cache_share_is_read_from_llama_cpp_and_openai_answers(monkeypatch):
    client, _sent = _client(monkeypatch, [
        _reply("a", usage={"prompt_tokens": 5000, "completion_tokens": 9}, timings={"prompt_n": 1200}),
        _reply("b", usage={"prompt_tokens": 4000, "completion_tokens": 3,
                           "prompt_tokens_details": {"cached_tokens": 3500}})])
    client.chat([{"role": "user", "content": "x"}])
    assert (client.last_usage["prompt_tokens"], client.last_usage["cached_tokens"]) == (5000, 3800)
    client.chat([{"role": "user", "content": "y"}])
    assert client.last_usage["cached_tokens"] == 3500


def test_the_llm_profile_says_what_the_server_does(monkeypatch):
    """superset supagent test-llm --profile: thinking, tool calls and the prompt cache."""
    tool_call = [{"id": "1", "function": {"name": "ticket_status", "arguments": "{\"number\": \"4711\"}"}}]
    bodies = [_reply("OK"), _reply("<think>x</think>OK", usage={"prompt_tokens": 20, "completion_tokens": 300}),
              _reply("", tool_calls=tool_call),
              _reply("t7", usage={"prompt_tokens": 3000, "completion_tokens": 1}, timings={"prompt_n": 3000}),
              _reply("c12", usage={"prompt_tokens": 3000, "completion_tokens": 1}, timings={"prompt_n": 12})]
    client, sent = _client(monkeypatch, bodies)
    out = client.profile()
    assert out["thinking"]["answered"] and out["tool_calls"]["works"] and out["prompt_cache"]["works"]
    assert out["prompt_cache"]["second"]["cached_tokens"] == 2988 and len(sent) == 5
