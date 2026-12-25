"""The ``Chunk`` model — one indexed unit of a file's content.

A chunk is entry-scoped metadata, not a namespace entry: its identity is
``(file, chunk_index)`` — the owning file's path plus its position in the
split — mirroring the ``chunks`` table's ``(entry_id, chunk_index)`` key. It
carries no ``path`` or ``name`` and is never placed in the namespace.

:meth:`Chunk.split_batch` is the production splitter: it dispatches each row's
split by file extension (notebooks, tree-sitter grammars, recursive
separators) and enumerates the resulting chunks in order. :meth:`Chunk.split`
is the single-item convenience over the same door.

    Chunk.split(file=Path("/src/auth.py"), content=source, ext="py", grammars=pool)

A caller that parses other things in the same call of the pool, as the index
pass does, takes the two halves apart: :meth:`Chunk.plan`, then
:meth:`Chunk.of_pieces`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, field_validator, model_validator

from vfs.models.chunking import (
    NOTEBOOK_EXTENSION,
    grammar_for_extension,
    plan_code,
    plan_notebook,
    plan_plain,
    split_planned,
)
from vfs.models.entry import ContentHash  # noqa: TC001 — Pydantic needs this at runtime for field resolution
from vfs.models.vector import Vector  # noqa: TC001 — Pydantic needs this at runtime for field resolution
from vfs.models.version import measure_text
from vfs.paths import Path  # noqa: TC001 — Pydantic needs this at runtime for field resolution

if TYPE_CHECKING:
    from collections.abc import Sequence

    from vfs.grammar import GrammarPool
    from vfs.models.chunking import SplitPlan


class Chunk(BaseModel):
    """One split unit of a file, addressed by its owning file + index.

    ``file`` references the owning file by its path — a reference, not this
    chunk's own address. ``content_hash`` is measured from ``content`` when not
    supplied; ``encoded`` is the gram-index dirty flag; ``embedding`` is
    populated by the indexing pipeline, never at split time.
    """

    file: Path
    chunk_index: int
    line_start: int
    line_end: int
    content: str
    content_hash: ContentHash | None = None
    encoded: bool = False
    embedding: Vector | None = None

    @field_validator("content")
    @classmethod
    def _reject_null_bytes(cls, value: str) -> str:
        """Reject null bytes in stored text — they are invalid in SQL text columns."""
        if "\x00" in value:
            msg = "content contains null bytes"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def _validate_shape(self) -> Chunk:
        if self.file == "/":
            msg = "file must reference a file, not the root"
            raise ValueError(msg)
        if self.chunk_index < 0:
            msg = f"chunk_index must be >= 0, got {self.chunk_index}"
            raise ValueError(msg)
        if self.line_start < 1 or self.line_end < self.line_start:
            msg = f"invalid line range: {self.line_start}..{self.line_end}"
            raise ValueError(msg)
        if self.content_hash is None:
            self.content_hash = measure_text(self.content).content_hash
        return self

    @classmethod
    def split(cls, *, file: Path, content: str, ext: str | None, grammars: GrammarPool) -> list[Chunk]:
        """:meth:`split_batch` for one ``(file, content, ext)`` row.

        An empty list signals "no split required" — content too short to form
        a trigram produces no chunks.
        """
        return cls.split_batch([(file, content, ext)], grammars=grammars)[0]

    @classmethod
    def split_batch(cls, files: Sequence[tuple[Path, str, str | None]], *, grammars: GrammarPool) -> list[list[Chunk]]:
        """Ordered chunks for many ``(file, content, ext)`` rows at once.

        The files that need a parse are parsed beside each other by the
        workers of *grammars*. Results are index-aligned with the input.
        """
        pieces = split_planned([cls.plan(content, ext) for _file, content, ext in files], grammars)
        return [cls.of_pieces(file, each) for (file, _content, _ext), each in zip(files, pieces, strict=True)]

    @staticmethod
    def plan(content: str, ext: str | None) -> SplitPlan:
        """Plan the split of *content* by its file extension *ext* (no leading dot).

        Notebooks are split by cell, extensions with a tree-sitter grammar
        take the structure-aware splitter, and everything else takes the
        recursive separator splitter.
        """
        if ext == NOTEBOOK_EXTENSION:
            return plan_notebook(content)
        grammar = grammar_for_extension(ext)
        return plan_plain(content) if grammar is None else plan_code(content, language=grammar)

    @classmethod
    def of_pieces(cls, file: Path, pieces: Sequence[tuple[str, int, int]]) -> list[Chunk]:
        """Return the chunks of *file* from its ``(text, line_start, line_end)`` pieces, numbered in order."""
        return [
            cls(file=file, chunk_index=chunk_index, content=text, line_start=start, line_end=end)
            for chunk_index, (text, start, end) in enumerate(pieces)
        ]
