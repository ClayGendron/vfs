"""A reply a peer can send as valid JSON is read back with a warning and never raises, here or onward."""

from __future__ import annotations

import copy
import json
from functools import partial
from typing import TYPE_CHECKING, Any

import pytest

from vfs.mcp.adapter import to_call_tool_result
from vfs.mcp.testing import from_call_tool_result
from vfs.results import ErrorKind, Rows

if TYPE_CHECKING:
    from collections.abc import Callable

DEEP = 5000
DEEP_OBJECTS = 900


def _parsed(text: str) -> Callable[[], Any]:
    return partial(json.loads, text)


def _deep_list(depth: int) -> list[Any]:
    """A list nested *depth* levels, built in a loop: Python 3.11's JSON decoder refuses such a text."""
    nested: list[Any] = []
    for _ in range(depth - 1):
        nested = [nested]
    return nested


def _deep_object(depth: int) -> Any:
    nested: Any = 1
    for _ in range(depth):
        nested = {"k": nested}
    return nested


HOSTILE: dict[str, Callable[[], Any]] = {
    "foreign-text-surrogate": _parsed('{"content":[{"type":"text","text":"a\\ud800b"}]}'),
    "foreign-structured-surrogate": _parsed('{"content":[],"structuredContent":{"k":"\\udc00"}}'),
    "foreign-link-name-surrogate": _parsed('{"content":[{"type":"resource_link","uri":"x:y","name":"\\ud800"}]}'),
    "foreign-image-mime-surrogate": _parsed('{"content":[{"type":"image","data":"AAAA","mimeType":"image/\\ud800"}]}'),
    "foreign-unknown-block-surrogate": _parsed('{"content":[{"type":"video","url":"\\ud800"}]}'),
    "foreign-error-text-surrogate": _parsed('{"isError":true,"content":[{"type":"text","text":"\\ud800"}]}'),
    "foreign-structured-surrogate-key": _parsed('{"content":[],"structuredContent":{"\\ud800":1}}'),
    "foreign-structured-deep-arrays": lambda: {"content": [], "structuredContent": {"a": _deep_list(DEEP)}},
    "foreign-structured-deep-objects": lambda: {"content": [], "structuredContent": _deep_object(DEEP_OBJECTS)},
    "foreign-unknown-block-deep": lambda: {"content": [{"type": "video", "x": _deep_list(DEEP)}]},
    "native-row-surrogate": _parsed(
        '{"structuredContent":{"success":true,"ops":["read"],"errors":[],'
        '"rows":[{"path":"/a","content":"\\ud800"}]},"content":[]}'
    ),
    "native-run-surrogate": _parsed(
        '{"structuredContent":{"success":true,"ops":["cli"],"errors":[],'
        '"stdout":"\\ud800","stderr":"","exit_code":0},"content":[]}'
    ),
    "native-unknown-key-deep": lambda: {
        "structuredContent": {"success": True, "ops": ["read"], "errors": [], "rows": [], "zzz": _deep_list(DEEP)},
        "content": [],
    },
}


@pytest.mark.parametrize("build", list(HOSTILE.values()), ids=list(HOSTILE))
def test_a_hostile_json_reply_is_read_with_a_warning_and_projects_onward(build: Callable[[], Any]) -> None:
    answer = from_call_tool_result(build(), at="/mcp/tool")
    assert ErrorKind.internal in [e.kind for e in answer.errors]
    answer.to_str()
    to_call_tool_result(answer, revision="2025-11-25").model_dump_json()


def test_the_deep_cases_nest_past_the_cut_without_parsing_a_text() -> None:
    depth, nested = 1, _deep_list(DEEP)
    while nested:
        depth, nested = depth + 1, nested[0]
    assert depth == DEEP
    assert json.dumps(_deep_list(3)) == "[[[]]]"


def test_a_lone_surrogate_is_replaced_and_the_rest_of_the_text_kept() -> None:
    reply = {"structuredContent": {"success": True, "ops": ["read"], "errors": [], "rows": [{"path": "/a"}]}}
    reply["structuredContent"]["rows"][0]["content"] = "a" + chr(0xD800) + "b"
    answer = from_call_tool_result(reply, at="/mcp/tool")
    assert isinstance(answer, Rows)
    assert [getattr(row, "content", None) for row in answer.rows] == ["a" + chr(0xFFFD) + "b"]


def test_reading_a_hostile_reply_leaves_the_reply_unchanged() -> None:
    reply = HOSTILE["foreign-text-surrogate"]()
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
