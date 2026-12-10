"""The body an append leaves: the stored body and the tail, under the rule that a row keeps its source."""

from __future__ import annotations

import pytest

from vfs.paths import Path
from vfs.results import ErrorKind, ResultError
from vfs.storage.editing import appended, applied_text, edited_entry
from vfs.storage.replace import EditOperation


@pytest.mark.parametrize(
    ("stored", "tail", "joined"),
    [
        ("line0\n", "line1\n", "line0\nline1\n"),
        ("", "first\n", "first\n"),
        ("kept", "", "kept"),
        ("caf", "é".encode(), "café"),
        (b"\x00\x01", b"\x02", b"\x00\x01\x02"),
        (b"\x00\x01", "é", b"\x00\x01\xc3\xa9"),
        (b"", "text", b"text"),
    ],
    ids=["text+text", "empty+text", "text+empty", "text+utf8-bytes", "bytes+bytes", "bytes+text", "empty-bytes+text"],
)
def test_a_row_keeps_its_source_when_the_joined_body_allows(
    stored: str | bytes, tail: str | bytes, joined: str | bytes
) -> None:
    assert appended(stored, tail) == joined
    assert type(appended(stored, tail)) is type(stored)


@pytest.mark.parametrize("tail", [b"\xff\xfe", b"nul\x00byte"], ids=["not-utf8", "a-nul"])
def test_a_text_row_becomes_bytes_when_the_tail_cannot_be_text(tail: bytes) -> None:
    assert appended("old ", tail) == b"old " + tail


def test_missed_edit_carries_new_present_only_when_new_is_in_text() -> None:
    hit = applied_text(Path("/a.txt"), kind="file", content="hello new\n", edits=[EditOperation("old", "new")])
    assert isinstance(hit, ResultError)
    assert (hit.kind, hit.data) == (ErrorKind.invalid, {"new_present": True})

    miss = applied_text(Path("/a.txt"), kind="file", content="hello world\n", edits=[EditOperation("old", "new")])
    assert isinstance(miss, ResultError)
    assert (miss.kind, miss.data) == (ErrorKind.invalid, None)

    via_edited = edited_entry(Path("/a.txt"), kind="file", content="hello new\n", edits=[EditOperation("old", "new")])
    assert isinstance(via_edited, ResultError)
    assert (via_edited.kind, via_edited.data) == (ErrorKind.invalid, {"new_present": True})
