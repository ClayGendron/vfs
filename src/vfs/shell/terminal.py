"""Private task-local capture hook for a terminal plain ``cat`` file open.

Lives on the ``vfs.shell`` rung and imports no MCP types. When a caller (such as
``vfs.mcp.line_tool``) enters :func:`capture_terminal_file`, :class:`OpenFileCache`
widens the single authorized ``fs.read`` for a machine-marked terminal open to
include scalar metadata columns and retains at most one bytes-sourced candidate
row (with raw bytes only when within ``max_bytes``, else metadata-only). After
normal shell completion, :func:`vfs.shell.host._driven` verifies the machine's
``terminal_span`` against the raw stdout bytes and populates ``capture.row``
and ``capture.wire_stdout`` with zero extra reads.
"""

from __future__ import annotations

import contextlib
from contextvars import ContextVar, Token
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Generator

    from vfs.models.entry import EntryRow

_TERMINAL_COLUMNS: Final[frozenset[str]] = frozenset(
    {
        "content",
        "data",
        "content_hash",
        "path",
        "kind",
        "source",
        "mime_type",
        "size_bytes",
        "version",
        "vid",
        "updated_at",
    }
)
"""Columns requested on the single authorized read of a terminal plain ``cat`` open."""


class TerminalCapture:
    """Task-local slot capturing at most one authorized bytes-sourced terminal ``cat`` open."""

    def __init__(self, max_bytes: int) -> None:
        self.max_bytes = max(0, max_bytes)
        self._open_key: str | None = None
        self._candidate: EntryRow | None = None
        self.row: EntryRow | None = None
        self.wire_stdout: str | None = None

    def record(self, open_key: str, row: EntryRow) -> None:
        """Retain *row* for *open_key*, evicting any prior candidate immediately."""
        if self.max_bytes > 0 and row.data is not None and len(row.data) <= self.max_bytes:
            kept = row
        else:
            kept = row.without_bytes()
        self._open_key = open_key
        self._candidate = kept

    def discard_open(self, open_key: str) -> None:
        """Drop the retained candidate when *open_key* fails or hits an eviction conflict."""
        if self._open_key == open_key:
            self._open_key = None
            self._candidate = None

    def get(self, open_key: str) -> EntryRow | None:
        """Return the retained candidate for *open_key*, or ``None`` if absent or evicted."""
        return self._candidate if self._open_key == open_key else None

    def release_candidate(self) -> None:
        """Release any unpromoted candidate row and its bytes."""
        self._open_key = None
        self._candidate = None


_ACTIVE_CAPTURE: ContextVar[TerminalCapture | None] = ContextVar("_vfs_terminal_capture", default=None)


@contextlib.contextmanager
def capture_terminal_file(max_bytes: int) -> Generator[TerminalCapture]:
    """Enable task-local capture of a completed terminal plain ``cat`` bytes file."""
    capture = TerminalCapture(max_bytes=max_bytes)
    token = _ACTIVE_CAPTURE.set(capture)
    try:
        yield capture
    finally:
        _ACTIVE_CAPTURE.reset(token)
        capture.release_candidate()


def active_capture() -> TerminalCapture | None:
    """Return the active task-local :class:`TerminalCapture`, if any."""
    return _ACTIVE_CAPTURE.get()


def clear_active_capture() -> Token[TerminalCapture | None]:
    """Clear the task-local capture slot for the duration of a shell execution."""
    return _ACTIVE_CAPTURE.set(None)


def restore_active_capture(token: Token[TerminalCapture | None]) -> None:
    """Restore the task-local capture slot after shell execution ends."""
    _ACTIVE_CAPTURE.reset(token)
