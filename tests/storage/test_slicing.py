"""The pure cut a ranged read serves: the range gate, the outward UTF-8 snap, and the cut of an ordinary read's rows.

The sweep runs every pair of offset and length from 0 to 80 over a body
of one-, two-, three- and four-byte characters against an oracle that
enumerates code-point boundaries, so the native and derived paths, which
share the snap, are held to one answer.
"""

from __future__ import annotations

import pytest

from vfs.models import Observation
from vfs.ops import ByteRange
from vfs.params import INT_CEILING
from vfs.paths import Path
from vfs.results import ErrorKind, Result, classified
from vfs.storage.slicing import range_violation, slice_rows, snap_text, text_window

BODY = "aé€😀" * 7 + "z" * 7
RAW = BODY.encode()
SPAN = range(81)


def _oracle(offset: int, length: int) -> tuple[str, int, int]:
    """The smallest whole-character interval covering ``[offset, offset+length)``, by code-point boundaries."""
    if length == 0 or offset >= len(RAW):
        return "", offset, 0
    bounds, at = [0], 0
    for char in BODY:
        at += len(char.encode())
        bounds.append(at)
    start = max(b for b in bounds if b <= offset)
    end = min(b for b in bounds if b >= min(offset + length, len(RAW)))
    return RAW[start:end].decode(), start, end - start


def test_every_small_window_snaps_to_whole_characters() -> None:
    for offset in SPAN:
        for length in SPAN:
            window = text_window(offset, length, INT_CEILING)
            buf = RAW[window.offset : window.offset + window.length]
            snapped = snap_text(buf, window.offset, offset, length)
            text = snapped.body.decode()
            assert (text, snapped.start, len(snapped.body)) == _oracle(offset, length), (offset, length)


def test_a_text_window_widens_by_three_bytes_each_side_and_stays_inside_the_ceiling() -> None:
    assert text_window(10, 5, INT_CEILING) == ByteRange(7, 11)
    assert text_window(1, 5, INT_CEILING) == ByteRange(0, 9)
    assert text_window(10, 0, INT_CEILING) == ByteRange(10, 0)
    top = text_window(INT_CEILING, INT_CEILING, INT_CEILING)
    assert top.offset + top.length == INT_CEILING


def test_the_continuation_example_serves_the_whole_emoji() -> None:
    raw = "a😀z".encode()
    snapped = snap_text(raw, 0, 2, 1)
    assert (snapped.body.decode(), snapped.start, len(snapped.body)) == ("😀", 1, 4)


def test_a_window_that_starts_inside_a_character_is_malformed() -> None:
    snapped = snap_text("😀".encode()[1:], 1, 1, 1)
    with pytest.raises(UnicodeDecodeError):
        snapped.body.decode()


@pytest.mark.parametrize(
    "value",
    [(1,), (1, 2, 3), "ab", 5, None, (True, 1), (1, False), (1.0, 2), (-1, 2), (1, -2), (INT_CEILING + 1, 0)],
)
def test_a_bad_range_is_named(value: object) -> None:
    assert range_violation(value, INT_CEILING) is not None


@pytest.mark.parametrize("value", [(0, 0), [3, 4], ByteRange(INT_CEILING, INT_CEILING)])
def test_a_good_range_passes(value: object) -> None:
    assert range_violation(value, INT_CEILING) is None


def test_the_cut_of_an_ordinary_read_keeps_errors_masks_and_order() -> None:
    text = Observation(path=Path._brand("/a.txt"), content="a😀z", source="text")
    data = Observation(path=Path._brand("/b.bin"), data=b"\x00\x01\x02\x03", source="bytes")
    bare = Observation(path=Path._brand("/c.txt"), kind="file", populated=frozenset({"path", "kind", "content"}))
    result = Result(ops=("read",), observations=[text, data, bare], errors=[])
    cut = slice_rows(result, ByteRange(2, 1))
    first, second, third = cut.observations
    assert (first.content, first.range_start, first.range_length) == ("😀", 1, 4)
    assert (second.data, second.range_start, second.range_length) == (b"\x02", 2, 1)
    assert {"range_start", "range_length"} <= first.populated and {"range_start", "range_length"} <= second.populated
    assert third.content is None and "range_start" not in third.populated
    failed = Result(ops=("read",), errors=[classified(ErrorKind.not_found, Path._brand("/x"))])
    assert slice_rows(failed, ByteRange(0, 1)).errors == failed.errors


def test_past_the_end_serves_an_empty_slice_at_the_offset() -> None:
    row = Observation(path=Path._brand("/a.txt"), content="abc", source="text")
    [cut] = slice_rows(Result(ops=("read",), observations=[row]), ByteRange(9, 4)).observations
    assert (cut.content, cut.range_start, cut.range_length) == ("", 9, 0)
