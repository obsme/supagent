"""(0.10.11) The classes of the 0.10.10 gates' misses: a tool call written as text, sizes in decimal units no one
asked for, a time of day asked and not given, a question back whose question ends no line."""
import json

from supagent.llm import markup_read

TOOLS = [{"type": "function", "function": {"name": "describe_data", "parameters": {"type": "object", "properties": {
    "index": {"type": "string"}, "limit": {"type": "integer"}, "fields": {"type": "array"}}}}},
         {"type": "function", "function": {"name": "execute_sql", "parameters": {"type": "object", "properties": {
             "sql": {"type": "string"}, "database_id": {"type": "integer"}}}}}]


def test_markup_call_read_as_a_call():
    msg = {"role": "assistant", "content": "<tool_call>\n<function=describe_data>\n<parameter=index>\napp-jobs"
                                           "\n</parameter>\n<parameter=limit>\n20\n</parameter>\n</function>\n</tool_call>"}
    out = markup_read(msg, TOOLS)
    assert out["content"] == ""
    call = out["tool_calls"][0]["function"]
    assert call["name"] == "describe_data"
    assert json.loads(call["arguments"]) == {"index": "app-jobs", "limit": 20}   # typed by the schema


def test_markup_text_before_kept_and_json_form():
    msg = {"content": "Let me look.\n<tool_call>\n{\"name\": \"execute_sql\", \"arguments\": {\"sql\": \"SELECT 1\"}}\n"
                      "</tool_call>"}
    out = markup_read(msg, TOOLS)
    assert out["content"] == "Let me look."
    assert json.loads(out["tool_calls"][0]["function"]["arguments"]) == {"sql": "SELECT 1"}


def test_markup_left_as_it_was():
    cut = {"content": "<tool_call>\n<function=describe_data>\n<parameter=index>\nplatform-prod"}
    assert markup_read(cut, TOOLS) is cut                       # cut before its end
    other = {"content": "<tool_call>\n<function=drop_table>\n<parameter=x>\ny\n</parameter>\n</function>\n</tool_call>"}
    assert markup_read(other, TOOLS) is other                   # a tool not offered
    assert markup_read(other, None) is other                    # no tool offered at all
    plain = {"content": "The answer is 42."}
    assert markup_read(plain, TOOLS) is plain
    done = {"content": "", "tool_calls": [{"id": "x"}]}
    assert markup_read(done, TOOLS) is done


