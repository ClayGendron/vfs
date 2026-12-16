"""Stored-script checks for ``exec``: executable bit, source budget, body decoding, and ``#!`` inspection.

A stored file is checked in strict order — bit, size, kind — so an unexecutable
file always answers ``permission_denied`` (126) regardless of size, and an
oversized binary or script answers ``budget_exhausted`` (137) before decoding.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from vfs.results import ErrorKind, ResultError, classified
from vfs.results.execution import shown_text

if TYPE_CHECKING:
    from vfs.models import EntryRow
    from vfs.paths import Path

MAX_READ_RANGE: Final = 2_147_483_647
"""Longest length a ranged ``read`` accepts; larger ``source_bytes`` budgets clamp here."""

SCRIPT_TEXT_COLUMNS: Final[frozenset[str]] = frozenset({"content", "executable", "source", "size_bytes"})
"""Columns requested on the first ranged read of a stored script."""

SCRIPT_BYTES_COLUMNS: Final[frozenset[str]] = frozenset({"data", "executable", "source", "size_bytes"})
"""Columns requested on the second ranged read when a stored file's source is ``bytes``."""

NO_BODY_DETAIL: Final = "cannot execute: the storage returned no body"
"""Refusal detail when a storage returns a non-empty file row without a body."""


@dataclass(frozen=True, slots=True)
class ScriptCheck:
    """Outcome of inspecting one ``read`` row for ``exec``.

    Exactly one of ``text``, ``need_bytes_read``, or ``refusal`` is active.
    """

    text: str | None = None
    need_bytes_read: bool = False
    refusal: ResultError | None = None


def script_read_range(source_bytes: int) -> tuple[int, int]:
    """Return the ``(0, length)`` byte range for reading a stored script under *source_bytes*."""
    return (0, min(source_bytes + 1, MAX_READ_RANGE))


def check_script_row(
    row: EntryRow,
    *,
    path: Path,
    source_bytes: int,
    from_bytes_read: bool,
) -> ScriptCheck:
    """Validate one ``EntryRow`` of a stored file in order: bit, size, body kind, and ``#!`` line."""
    if row.executable is not True:
        return ScriptCheck(refusal=classified(ErrorKind.permission_denied, path, detail=_NO_BIT_DETAIL))
    if row.size_bytes is not None and row.size_bytes > source_bytes:
        return ScriptCheck(refusal=_too_long(path, source_bytes))

    if not from_bytes_read:
        if row.source == "bytes":
            return ScriptCheck(need_bytes_read=True)
        if row.content is None:
            if row.size_bytes != 0:
                return ScriptCheck(refusal=classified(ErrorKind.wrong_kind, path, detail=NO_BODY_DETAIL))
            text = ""
        else:
            if row.size_bytes is None and len(row.content.encode("utf-8", errors="surrogatepass")) > source_bytes:
                return ScriptCheck(refusal=_too_long(path, source_bytes))
            text = row.content
    else:
        if row.source == "text":
            return ScriptCheck(refusal=classified(ErrorKind.conflict, path, detail=_REWRITTEN_DETAIL))
        if row.data is None:
            if row.size_bytes != 0:
                return ScriptCheck(refusal=classified(ErrorKind.wrong_kind, path, detail=NO_BODY_DETAIL))
            raw = b""
        else:
            raw = row.data
            if row.size_bytes is None and len(raw) > source_bytes:
                return ScriptCheck(refusal=_too_long(path, source_bytes))
        if b"\x00" in raw:
            return ScriptCheck(refusal=classified(ErrorKind.wrong_kind, path, detail=_BINARY_DETAIL))
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return ScriptCheck(refusal=classified(ErrorKind.wrong_kind, path, detail=_BINARY_DETAIL))

    text = text.removeprefix("\ufeff")
    refusal = _check_shebang(text, path)
    if refusal is not None:
        return ScriptCheck(refusal=refusal)
    return ScriptCheck(text=text)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_NO_BIT_DETAIL: Final = "the file does not carry the executable bit"
_BINARY_DETAIL: Final = "cannot execute binary file: Exec format error"
_REWRITTEN_DETAIL: Final = "cannot execute: the file changed between reads"
_EMPTY_SHEBANG_DETAIL: Final = "bad interpreter: the #! line names nothing"
_FURTHER_WORD_DETAIL: Final = (
    "bad interpreter: a word after the shell's name on the #! line is not taken; "
    "set the option with set on the next line"
)
_SHELL_NAMES: Final[frozenset[str]] = frozenset({"bash", "sh"})
_INTERPRETER_LIMIT: Final = 127


def _too_long(path: Path, source_bytes: int) -> ResultError:
    """Build the ``budget_exhausted`` refusal for a script exceeding *source_bytes*."""
    return classified(
        ErrorKind.budget_exhausted,
        path,
        detail=f"source budget of {source_bytes} exceeded",
        data={"budget": "source_bytes", "limit": source_bytes},
    )


def _check_shebang(text: str, path: Path) -> ResultError | None:
    """Validate an optional leading ``#!`` line; return ``None`` if the shell may run *text*."""
    if not text.startswith("#!"):
        return None
    after = text[2:]
    nl = after.find("\n")
    first_line = after if nl < 0 else after[:nl]
    words = [word for word in first_line.replace("\t", " ").split(" ") if word]
    if not words:
        return classified(ErrorKind.wrong_kind, path, detail=_EMPTY_SHEBANG_DETAIL)
    first, *rest = words
    if not first.startswith("/"):
        return _bad_interpreter(path, first)
    last = first.rsplit("/", 1)[-1]
    if last in _SHELL_NAMES:
        if not rest:
            return None
        return classified(ErrorKind.wrong_kind, path, detail=_FURTHER_WORD_DETAIL)
    if last == "env":
        passed = False
        idx = 0
        while idx < len(rest) and rest[idx].startswith("-"):
            passed = True
            idx += 1
        tail = rest[idx:]
        if not tail:
            return _bad_interpreter(path, first)
        if tail[0] in _SHELL_NAMES:
            if not passed and len(tail) == 1:
                return None
            return classified(ErrorKind.wrong_kind, path, detail=_FURTHER_WORD_DETAIL)
        return _bad_interpreter(path, tail[0])
    return _bad_interpreter(path, first)


def _bad_interpreter(path: Path, interpreter: str) -> ResultError:
    """Format the ``bad interpreter`` refusal with *interpreter* bounded to 127 UTF-8 bytes and escaped."""
    shown = shown_text(_cut_utf8_bytes(interpreter, _INTERPRETER_LIMIT))
    return classified(ErrorKind.wrong_kind, path, detail=f"{shown}: bad interpreter: No such file or directory")


def _cut_utf8_bytes(text: str, limit: int) -> str:
    """Cut *text* to at most *limit* UTF-8 bytes without splitting a multi-byte character."""
    head = text[:limit]
    encoded = head.encode("utf-8", errors="replace")
    if len(encoded) <= limit:
        return head
    end = limit
    while end > 0 and (encoded[end] & 0xC0) == 0x80:
        end -= 1
    return encoded[:end].decode("utf-8")
