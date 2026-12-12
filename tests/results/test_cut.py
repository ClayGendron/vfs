"""The cut of a body of blocks: whole blocks from the top, then whole lines of the first that does not fit."""

from __future__ import annotations

from typing import SupportsIndex

import pytest

from vfs.results.cut import RENDER_CHARACTER_BUDGET, Block, Body, Cut, checked_budget, cut_body


def test_the_declared_budget() -> None:
    assert RENDER_CHARACTER_BUDGET == 32_768


def test_a_bad_budget_raises() -> None:
    """Breaks if a bool passes as the integer it subclasses, or a budget below one is taken as no budget."""
    assert checked_budget(None) is None
    assert checked_budget(7) == 7
    for low in (0, -1):
        with pytest.raises(ValueError, match="budget"):
            checked_budget(low)
    for wrong in (True, 1.5, "10"):
        with pytest.raises(TypeError, match="budget"):
            checked_budget(wrong)


def test_a_body_that_fits_is_kept_whole() -> None:
    body = Body([Block("a", 1, ("/a",)), Block("b\nc", 1, ("/b",)), Block("head", 0, ())], "\n")
    joined = "a\nb\nc\nhead"
    cut = cut_body(body, len(joined))
    assert (cut.text, cut.characters_removed, cut.rows_remaining, cut.shown) == (joined, 0, 0, {"/a", "/b"})


def test_the_cut_keeps_whole_blocks_then_whole_lines_of_the_next() -> None:
    """Breaks if the cut ends inside a line, or keeps the newline after the last line it keeps of a block."""
    body = Body([Block("a1", 1, ("/a",)), Block("b1\nb2", 1, ("/b",)), Block("c1\nc2\nc3", 2, ("/c",))], "\n")
    joined = "a1\nb1\nb2\nc1\nc2\nc3"
    for allowance in (14, 15, 16):
        cut = cut_body(body, allowance)
        assert cut.text == "a1\nb1\nb2\nc1\nc2"
        assert cut.characters_removed + len(cut.text) == len(joined)
        assert cut.rows_remaining == 2
        assert cut.shown == {"/a", "/b"}
        assert cut.open_line


def test_a_line_longer_than_the_allowance_is_removed_whole() -> None:
    cut = cut_body(Body([Block("x" * 5_000, 1, ("/x",))], "\n"), 200)
    assert cut == Cut("", 5_000, 1, frozenset(), open_line=False)


def test_a_block_of_one_line_is_kept_whole_or_not_at_all() -> None:
    """Breaks if a printed line is kept without its newline."""
    body = Body([Block("abc\n", 1, ())], "")
    nothing = cut_body(body, 3)
    assert (nothing.text, nothing.characters_removed, nothing.rows_remaining) == ("", 4, 1)
    assert cut_body(body, 4).text == "abc\n"


def test_a_last_line_without_its_newline_is_a_row() -> None:
    cut = cut_body(Body([Block("a\n", 1, ()), Block("b", 1, ())], ""), 2)
    assert (cut.text, cut.characters_removed, cut.rows_remaining) == ("a\n", 1, 1)


def test_a_kept_whole_block_keeps_its_final_newline() -> None:
    """Breaks if a whole block loses its last newline, or the separator before a block nothing of is kept stays."""
    body = Body([Block("x\ny\n", 1, ()), Block("z", 1, ())], "\n")
    whole = cut_body(body, 4)
    assert (whole.text, whole.open_line) == ("x\ny\n", False)
    partial = cut_body(body, 3)
    assert (partial.text, partial.open_line) == ("x", True)


def test_only_a_newline_ends_a_line() -> None:
    """Breaks if a carriage return or a line separator is read as the end of a line."""
    body = Body([Block("a\rb\u2028c\nd", 1, ())], "\n")
    assert cut_body(body, 6).text == "a\rb\u2028c"
    assert cut_body(body, 4).text == ""


class _CountedSlices(str):
    """A block's text that counts how often it is sliced, so a pin counts copies and never a clock."""

    slices = 0

    def __getitem__(self, key: SupportsIndex | slice) -> str:
        if isinstance(key, slice):
            type(self).slices += 1
        return super().__getitem__(key)


def test_the_cut_of_a_block_copies_its_kept_lines_once() -> None:
    """Breaks if the cut copies a prefix for every line it keeps, which costs the square of the allowance."""
    text = _CountedSlices("a\n" * 1_000)
    _CountedSlices.slices = 0
    cut = cut_body(Body([Block(text, 1, ())], "\n"), 1_000)
    assert cut.text == "a\n" * 499 + "a"
    assert _CountedSlices.slices == 1


def test_cut_body_tracks_kept_indices_and_supports_whole_blocks_and_accept() -> None:
    b0 = Block("alpha\nbeta", 1, ("/b",), (5,), (9,))
    b1 = Block("gamma\ndelta", 1, ("/a",), (2, 5), (3,))
    b2 = Block("epsilon", 1, ("/c",), (0,), (1,))
    body = Body([b0, b1, b2], "\n")

    # Partial lines under whole_blocks=False keep partial text without finishing b1's indices.
    partial = cut_body(body, len("alpha\nbeta\ngamma"))
    assert partial.text == "alpha\nbeta\ngamma"
    assert partial.kept_indices == (5,)
    assert partial.kept_secondary_indices == (9,)

    # whole_blocks=True omits partial lines of b1 cleanly.
    whole = cut_body(body, len("alpha\nbeta\ngamma"), whole_blocks=True)
    assert whole.text == "alpha\nbeta"
    assert whole.kept_indices == (5,)
    assert whole.kept_secondary_indices == (9,)

    # accept returning False stops cleanly before the rejected block and deduplicates ascending indices.
    seen: list[tuple[int, ...]] = []

    def stop_at_zero(block: Block) -> bool:
        seen.append(block.indices)
        return 0 not in block.indices

    accepted = cut_body(body, 1_000, whole_blocks=True, accept=stop_at_zero)
    assert accepted.text == "alpha\nbeta\ngamma\ndelta"
    assert accepted.kept_indices == (2, 5)
    assert accepted.kept_secondary_indices == (3, 9)
    assert seen == [(5,), (2, 5), (0,)]
