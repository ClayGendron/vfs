"""A reply a peer can send as valid JSON is read back with a warning and never raises, here or onward."""

from __future__ import annotations

import copy
import json

import pytest

from vfs.mcp.adapter import from_call_tool_result, to_call_tool_result
from vfs.results import ErrorKind, Rows

DEEP = 5000
HOSTILE: dict[str, str] = {
    "foreign-text-surrogate": '{"content":[{"type":"text","text":"a\\ud800b"}]}',
    "foreign-structured-surrogate": '{"content":[],"structuredContent":{"k":"\\udc00"}}',
    "foreign-link-name-surrogate": '{"content":[{"type":"resource_link","uri":"x:y","name":"\\ud800"}]}',
    "foreign-image-mime-surrogate": '{"content":[{"type":"image","data":"AAAA","mimeType":"image/\\ud800"}]}',
    "foreign-unknown-block-surrogate": '{"content":[{"type":"video","url":"\\ud800"}]}',
    "foreign-error-text-surrogate": '{"isError":true,"content":[{"type":"text","text":"\\ud800"}]}',
    "foreign-structured-surrogate-key": '{"content":[],"structuredContent":{"\\ud800":1}}',
    "foreign-structured-deep-arrays": '{"content":[],"structuredContent":{"a":' + "[" * DEEP + "]" * DEEP + "}}",
    "foreign-structured-deep-objects": '{"content":[],"structuredContent":' + '{"k":' * 900 + "1" + "}" * 900 + "}",
    "foreign-unknown-block-deep": '{"content":[{"type":"video","x":' + "[" * DEEP + "]" * DEEP + "}]}",
    "native-row-surrogate": (
        '{"structuredContent":{"success":true,"ops":["read"],"errors":[],'
        '"rows":[{"path":"/a","content":"\\ud800"}]},"content":[]}'
    ),
    "native-run-surrogate": (
        '{"structuredContent":{"success":true,"ops":["cli"],"errors":[],'
        '"stdout":"\\ud800","stderr":"","exit_code":0},"content":[]}'
    ),
    "native-unknown-key-deep": (
        '{"structuredContent":{"success":true,"ops":["read"],"errors":[],"rows":[],"zzz":'
        + "[" * DEEP
        + "]" * DEEP
        + '},"content":[]}'
    ),
}


@pytest.mark.parametrize("text", list(HOSTILE.values()), ids=list(HOSTILE))
def test_a_hostile_json_reply_is_read_with_a_warning_and_projects_onward(text: str) -> None:
    answer = from_call_tool_result(json.loads(text), at="/mcp/tool")
    assert ErrorKind.internal in [e.kind for e in answer.errors]
    answer.to_str()
    to_call_tool_result(answer, revision="2025-11-25").model_dump_json()


def test_a_lone_surrogate_is_replaced_and_the_rest_of_the_text_kept() -> None:
    reply = {"structuredContent": {"success": True, "ops": ["read"], "errors": [], "rows": [{"path": "/a"}]}}
    reply["structuredContent"]["rows"][0]["content"] = "a" + chr(0xD800) + "b"
    answer = from_call_tool_result(reply, at="/mcp/tool")
    assert isinstance(answer, Rows)
    assert [getattr(row, "content", None) for row in answer.rows] == ["a" + chr(0xFFFD) + "b"]


def test_reading_a_hostile_reply_leaves_the_reply_unchanged() -> None:
    reply = json.loads(HOSTILE["foreign-text-surrogate"])
    before = copy.deepcopy(reply)
    from_call_tool_result(reply, at="/mcp/tool")
    assert reply == before


def test_a_reply_nested_within_the_bound_is_read_whole_and_without_a_warning() -> None:
    depth = 150
    reply = json.loads('{"content":[],"structuredContent":{"a":' + "[" * depth + "]" * depth + "}}")
    answer = from_call_tool_result(reply, at="/mcp/tool")
    assert answer.errors == []
    to_call_tool_result(answer, revision="2025-11-25").model_dump_json()


def test_a_raw_mapping_with_a_key_that_is_not_text_is_read_without_a_warning() -> None:
    answer = from_call_tool_result({"content": [], "structuredContent": {1: "one"}}, at="/mcp/tool")
    assert answer.errors == []
