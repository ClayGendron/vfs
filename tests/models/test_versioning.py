"""Tests for ``vfs.models.versioning`` — diff computation, application, replay.

``Version`` model behavior lives in ``test_models.py``; this file pins
the diff machinery's edges: the empty diff in both directions, junk that
parses to no patch, creation from an empty base, the missing-trailing-
newline marker, and replay's snapshot-first contract.
"""

from __future__ import annotations

import random

import pytest

from tests.support.oracles.diff import oracle_line_diff_stats
from vfs.models.versioning import (
    _NO_NEWLINE_MARKER,
    DIFF_MAX_EDIT_DISTANCE,
    apply_diff,
    compute_diff,
    diff_line_count,
    line_diff_stats,
    line_diff_stats_batch,
    reconstruct_version,
)


def test_compute_diff_of_identical_content_is_empty() -> None:
    assert compute_diff("a\nb\n", "a\nb\n") == ""


def test_apply_empty_diff_returns_the_base() -> None:
    assert apply_diff("base\n", "") == "base\n"


def test_apply_diff_that_parses_to_no_patch_returns_the_base() -> None:
    assert apply_diff("base\n", "not a unified diff\n") == "base\n"


def test_apply_diff_rejects_out_of_bounds_hunk() -> None:
    diff = compute_diff("a\nb\nc\nd\n", "a\nb\nc\nX\n")
    with pytest.raises(ValueError, match="Hunk out of bounds"):
        apply_diff("only one line\n", diff)


def test_diff_from_an_empty_base_roundtrips() -> None:
    diff = compute_diff("", "hello\nworld\n")
    assert apply_diff("", diff) == "hello\nworld\n"


def test_roundtrip_without_a_trailing_newline() -> None:
    old, new = "a\nb", "a\nc"
    assert apply_diff(old, compute_diff(old, new)) == new


def test_no_newline_marker_lands_after_a_trailing_context_line() -> None:
    # Format-level pin: apply_diff tolerates a missing marker, so a
    # round-trip cannot catch this — the diff string itself must show it.
    assert compute_diff("x\ny\nb", "z\ny\nb").endswith(_NO_NEWLINE_MARKER)


def test_reconstruct_of_no_versions_is_empty() -> None:
    assert reconstruct_version([]) == ""


def test_reconstruct_requires_a_snapshot_first() -> None:
    with pytest.raises(ValueError, match="snapshot"):
        reconstruct_version([(False, "diff")])


def test_reconstruct_replays_diffs_and_later_snapshots() -> None:
    v1, v2, v3 = "one\n", "one\ntwo\n", "three\n"
    assert reconstruct_version([(True, v1), (False, compute_diff(v1, v2))]) == v2
    assert reconstruct_version([(True, v1), (False, compute_diff(v1, v2)), (True, v3)]) == v3


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("", "", (0, 0)),
        ("", "hello\n", (1, 0)),
        ("", "a\nb\nc", (3, 0)),
        ("a\nb\n", "a\nb\n", (0, 0)),
        ("a\nb\n", "a\nb\nc\nd\n", (2, 0)),
        ("a\nc\n", "a\nb\nc\n", (1, 0)),
        ("a\nb", "a\nb\nb", (1, 0)),
        ("a\nb\n", "a\nb\nb\n", (1, 0)),
        ("a\nb", "a\nb\nc\n", (2, 1)),
        ("a\nb", "a\nbx", (1, 1)),
        ("a\nb", "a\nb\n", (1, 1)),
        ("a\nb\nc\n", "a\nc\n", (0, 1)),
        ("a\nb\nc\n", "a\nB1\nB2\nc\n", (2, 1)),
        ("a\nb\n", "", (0, 2)),
        ("a\r\n", "a\n", (1, 1)),
        ("a\u2028", "a\u2028b", (1, 1)),
        ("a\x0cb\n", "a\x0cb\nc\n", (1, 0)),
    ],
)
def test_line_diff_stats_counts_added_and_removed_lines(old: str, new: str, expected: tuple[int, int]) -> None:
    assert line_diff_stats(old, new) == expected
    assert oracle_line_diff_stats(old, new) == expected


def test_line_diff_stats_matches_dp_oracle_on_random_and_repetitive_inputs() -> None:
    rng = random.Random(20261209)
    alphabet = ["a", "b", "c", "a\r", "x\u2028y", "z\x0cw", ""]
    pairs: list[tuple[str, str]] = []
    for _ in range(80):
        old_lines = [rng.choice(alphabet) for _ in range(rng.randint(0, 14))]
        new_lines = [rng.choice(alphabet) for _ in range(rng.randint(0, 14))]
        old = "\n".join(old_lines) + ("\n" if old_lines and rng.random() < 0.6 else "")
        new = "\n".join(new_lines) + ("\n" if new_lines and rng.random() < 0.6 else "")
        pairs.append((old, new))
        assert diff_line_count(old) == oracle_line_diff_stats("", old)[0]
        assert line_diff_stats(old, new) == oracle_line_diff_stats(old, new)
    assert line_diff_stats_batch([]) == []
    assert line_diff_stats_batch(pairs) == [oracle_line_diff_stats(a, b) for a, b in pairs]


def test_line_diff_stats_handles_repetitive_lines_and_respects_edit_distance_cap() -> None:
    assert line_diff_stats("line1\nline2\n" * 450, "line1\nchanged\n" * 450) == (450, 450)
    assert line_diff_stats("line1\nline2\n" * 20, "line1\nchanged\n" * 20, max_edit_distance=39) is None
    assert line_diff_stats("line1\nline2\n" * 20, "line1\nchanged\n" * 20, max_edit_distance=40) == (20, 20)
    assert DIFF_MAX_EDIT_DISTANCE == 4_096
