"""The cut of an answer's text to a budget of characters, by whole lines, with the rows it left out counted.

An arrangement draws its body as a list of blocks joined by one separator.
A block is a run of whole lines of the body, with the number of rows it
finishes and the paths of those rows. A line ends at ``"\\n"`` and at
nothing else. A text that ends in ``"\\n"`` has no empty line after it, so
``"a\\nb\\n"`` holds two lines, as ``head`` and ``wc -l`` count them.

:func:`cut_body` keeps whole blocks from the top. Of the first block that
does not fit, it keeps the longest run of its first lines that fits,
short of the whole block, and never the ``"\\n"`` after the last of them.
A block of one line is kept whole or not at all, so a printed line
``abc\\n`` is never kept as ``abc``. A line longer by itself than what is
left is removed whole. The separator before a block is kept only with at
least one line of that block. So the cut never ends inside a line, and
half a path or half a table row never reads as complete.

The module knows no verb. What an arrangement draws, the marker and the
parts of a text that are never cut belong to the renderer.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Callable

RENDER_CHARACTER_BUDGET: Final[int] = 32_768
"""The declared budget of an answer's text in characters: what ``to_str(budget=...)`` is handed, and a reply's bound."""

# ---------------------------------------------------------------------------
# A body of blocks
# ---------------------------------------------------------------------------


class Block(NamedTuple):
    """A run of whole lines of a body, with the rows, paths, and input indices it finishes."""

    text: str
    """The lines exactly as the arrangement draws them. They end in ``"\\n"`` only where the drawn text does."""
    rows: int
    """The rows this block finishes. A heading finishes none, and a row cut part way is not finished."""
    paths: tuple[str, ...]
    """The path of each row the block finishes, as the row reports it. Only a listing fills it."""
    indices: tuple[int, ...] = ()
    """Original input indices of primary items (rows, nodes, grants, members) this block finishes."""
    secondary_indices: tuple[int, ...] = ()
    """Original input indices of secondary items (graph edges) this block finishes."""
    footer: str = ""
    """An optional uncut footer line (such as a slice marker) attached to this block."""


class Body(NamedTuple):
    """An arrangement's body: its blocks in the order drawn, and the separator between two of them."""

    blocks: list[Block]
    separator: str

    @property
    def text(self) -> str:
        """The whole body: every block joined by the separator."""
        return self.separator.join(_with_footer(block.text, block.footer) for block in self.blocks)


class Cut(NamedTuple):
    """What :func:`cut_body` kept of a body, and what it left out."""

    text: str
    """The kept body: whole blocks, then whole lines of the first block that did not fit."""
    characters_removed: int
    """The body's length less the kept text and uncut footer's length."""
    rows_remaining: int
    """The rows of every block not kept whole, so a row cut part way counts."""
    shown: frozenset[str]
    """The paths of the blocks kept whole."""
    open_line: bool = False
    """Whether the kept text's last line is kept without its ``"\\n"``, so the next line needs one first."""
    kept_indices: tuple[int, ...] = ()
    """Primary input indices finished by blocks kept whole, deduplicated in ascending order."""
    kept_secondary_indices: tuple[int, ...] = ()
    """Secondary input indices finished by blocks kept whole, deduplicated in ascending order."""
    footer: str = ""
    """The uncut footer of the cut block, if one was carried and belongs to the cut text."""


# ---------------------------------------------------------------------------
# The budget and the cut
# ---------------------------------------------------------------------------


def checked_budget(budget: object) -> int | None:
    """Return *budget* when it is ``None`` or a positive integer, and raise otherwise.

    A ``bool``, a ``float``, a ``str`` or any other type raises
    ``TypeError``. An integer below 1 raises ``ValueError``.
    """
    if budget is None:
        return None
    if isinstance(budget, bool) or not isinstance(budget, int):
        msg = f"budget must be a positive int or None, not {type(budget).__name__}"
        raise TypeError(msg)
    if budget < 1:
        msg = f"budget must be at least 1, not {budget}"
        raise ValueError(msg)
    return budget


def cut_body(
    body: Body,
    allowance: int,
    *,
    whole_blocks: bool = False,
    accept: Callable[[Block], bool] | None = None,
) -> Cut:
    """Return the longest head of *body* that fits in *allowance* characters and passes *accept*.

    Blocks are kept whole while they fit *allowance* and *accept* (when
    given) returns ``True``. When *whole_blocks* is ``False`` and a block
    overflows *allowance*, the longest proper run of its first lines that
    fits is kept without its trailing ``"\\n"`` and without finishing that
    block's indices. When *whole_blocks* is ``True`` or *accept* returns
    ``False``, the cut stops cleanly before the overflowing block.
    """
    kept: list[str] = []
    used = 0
    rows = 0
    shown: set[str] = set()
    kept_indices: set[int] = set()
    kept_secondary: set[int] = set()
    open_line = False
    cut_footer = ""
    for block in body.blocks:
        start = used + (len(body.separator) if kept else 0)
        full_len = _with_footer_len(block.text, block.footer)
        if start + full_len <= allowance and (accept is None or accept(block)):
            full = _with_footer(block.text, block.footer)
            kept.append(full)
            used = start + full_len
            rows += block.rows
            shown.update(block.paths)
            kept_indices.update(block.indices)
            kept_secondary.update(block.secondary_indices)
            open_line = not full.endswith("\n")
            continue
        if not whole_blocks and start + full_len > allowance:
            head = _lines_that_fit(block.text, allowance - start)
            if head is not None:
                kept.append(head)
                open_line = True
            if block.footer and (head is not None or len(body.blocks) == 1):
                cut_footer = block.footer
        break
    text = body.separator.join(kept)
    total = sum(block.rows for block in body.blocks)
    length = sum(_with_footer_len(block.text, block.footer) for block in body.blocks) + len(body.separator) * max(
        0, len(body.blocks) - 1
    )
    kept_len = _with_footer_len(text, cut_footer)
    return Cut(
        text,
        max(0, length - kept_len),
        total - rows,
        frozenset(shown),
        open_line,
        tuple(sorted(kept_indices)),
        tuple(sorted(kept_secondary)),
        cut_footer,
    )


def _with_footer_len(text: str, footer: str) -> int:
    """Length of :func:`_with_footer` without allocating a concatenated string."""
    if not footer:
        return len(text)
    if not text:
        return len(footer)
    return len(text) + len(footer) + (0 if text.endswith("\n") else 1)


def _with_footer(text: str, footer: str) -> str:
    """Append *footer* to *text* without inserting a blank line after a trailing newline."""
    if not footer:
        return text
    if not text:
        return footer
    if text.endswith("\n"):
        return f"{text}{footer}"
    return f"{text}\n{footer}"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _lines_that_fit(text: str, room: int) -> str | None:
    """The longest proper run of the first lines of *text* within *room* characters, or ``None`` for no line."""
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
    end = -1
    length = -1
    for line in lines[:-1]:
        length += 1 + len(line)
        if length > room:
            break
        end = length
    return None if end < 0 else text[:end]
