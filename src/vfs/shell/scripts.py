"""Stored-script loading and execution for ``exec``: bounded reads, checks, and shell handoff.

A stored file is validated in strict order — executable bit, source budget,
body kind, and ``#!`` line — so an unexecutable file always answers
``permission_denied`` (126) regardless of size, and an oversized binary or
script answers ``budget_exhausted`` (137) before decoding.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from vfs.results import ErrorKind, ResultError, Run, classified, refused
from vfs.results.execution import shown_text
from vfs.shell.host import effective_script_source_bytes, run_script
from vfs.steps import INT_CEILING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from vfs.authority import Authority
    from vfs.models import EntryRow
    from vfs.paths import Path
    from vfs.shell.budgets import RouterLines
    from vfs.shell.invocation import Router

MAX_READ_RANGE: Final = INT_CEILING
"""Longest length a ranged ``read`` accepts; larger ``source_bytes`` budgets clamp here."""

SCRIPT_TEXT_COLUMNS: Final[frozenset[str]] = frozenset({"content", "executable", "source", "size_bytes"})
"""Columns requested on the first ranged read of a stored script."""

SCRIPT_BYTES_COLUMNS: Final[frozenset[str]] = frozenset({"data", "executable", "source", "size_bytes"})
"""Columns requested on the second ranged read when a stored file's source is ``bytes``."""

_NO_BODY_DETAIL: Final = "cannot execute: the storage returned no body"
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


# ---------------------------------------------------------------------------
# Reading and running stored scripts
# ---------------------------------------------------------------------------


def script_read_range(source_bytes: int) -> tuple[int, int]:
    """Return the ``(0, length)`` byte range for reading a stored script under *source_bytes*."""
    return (0, min(source_bytes + 1, MAX_READ_RANGE))


async def read_stored_script(
    router: Router,
    path: Path,
    *,
    source_bytes: int,
    authority: Authority,
) -> str | list[ResultError]:
    """Fetch and validate a stored script at *path* in one (or two for bytes) bounded ``read`` calls."""
    byte_range = script_read_range(source_bytes)
    first = await _fetch_script_row(router, path, SCRIPT_TEXT_COLUMNS, byte_range, authority)
    if isinstance(first, list):
        return first
    checked: str | _NeedBytes | ResultError = _check_first_row(first, path=path, source_bytes=source_bytes)
    if isinstance(checked, _NeedBytes):
        second = await _fetch_script_row(router, path, SCRIPT_BYTES_COLUMNS, byte_range, authority)
        if isinstance(second, list):
            return second
        checked = _check_bytes_row(second, path=path, source_bytes=source_bytes)
    if isinstance(checked, ResultError):
        return [checked]
    return checked


async def run_stored_script(
    router: Router,
    path: Path,
    *,
    authority: Authority,
    lines: RouterLines,
    args: Sequence[str] = (),
    cwd: str = "/",
    stdin: bytes | None = None,
    env: Mapping[str, str] | None = None,
) -> Run:
    """Read, check, and execute a stored script at *path* through *router* as *authority*."""
    source_bytes = effective_script_source_bytes(lines)
    loaded = await read_stored_script(router, path, source_bytes=source_bytes, authority=authority)
    if isinstance(loaded, list):
        return refused("exec", *loaded, answer=Run)
    return await run_script(
        router,
        loaded,
        authority,
        lines,
        name=str(path),
        args=args,
        cwd=cwd,
        stdin=stdin,
        env=env,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


class _NeedBytes:
    """Sentinel returned by :func:`_check_first_row` when a ``bytes``-sourced file needs a second read."""

    __slots__ = ()


_NEED_BYTES: Final = _NeedBytes()


async def _fetch_script_row(
    router: Router,
    path: Path,
    columns: frozenset[str],
    byte_range: tuple[int, int],
    authority: Authority,
) -> EntryRow | list[ResultError]:
    """Read one bounded row for a stored script through *router*, or the errors that stopped it."""
    answer = await router.read(str(path), columns=columns, range=byte_range, authority=authority)
    if not answer.success:
        return list(answer.errors)
    if not answer.rows:
        return [classified(ErrorKind.wrong_kind, path, detail=_NO_BODY_DETAIL)]
    return answer.rows[0]


def _check_bit_and_size(row: EntryRow, *, path: Path, source_bytes: int) -> ResultError | None:
    """Check executable bit first, then reported ``size_bytes`` against *source_bytes*."""
    if row.executable is not True:
        return classified(ErrorKind.permission_denied, path, detail=_NO_BIT_DETAIL)
    if row.size_bytes is not None and row.size_bytes > source_bytes:
        return _too_long(path, source_bytes)
    return None


def _check_first_row(row: EntryRow, *, path: Path, source_bytes: int) -> str | _NeedBytes | ResultError:
    """Validate the first (text-projected) ``EntryRow``; return ``_NEED_BYTES`` for ``bytes``-sourced rows."""
    if (refusal := _check_bit_and_size(row, path=path, source_bytes=source_bytes)) is not None:
        return refusal
    if row.source == "bytes":
        return _NEED_BYTES
    if row.content is None:
        if row.size_bytes != 0:
            return classified(ErrorKind.wrong_kind, path, detail=_NO_BODY_DETAIL)
        text = ""
    else:
        if row.size_bytes is None and len(row.content.encode("utf-8", errors="surrogatepass")) > source_bytes:
            return _too_long(path, source_bytes)
        text = row.content
    return _finish_script_text(text, path)


def _check_bytes_row(row: EntryRow, *, path: Path, source_bytes: int) -> str | ResultError:
    """Validate the second (bytes-projected) ``EntryRow`` and decode UTF-8 text."""
    if (refusal := _check_bit_and_size(row, path=path, source_bytes=source_bytes)) is not None:
        return refusal
    if row.source == "text":
        return classified(ErrorKind.conflict, path, detail=_REWRITTEN_DETAIL)
    if row.data is None:
        if row.size_bytes != 0:
            return classified(ErrorKind.wrong_kind, path, detail=_NO_BODY_DETAIL)
        raw = b""
    else:
        raw = row.data
        if row.size_bytes is None and len(raw) > source_bytes:
            return _too_long(path, source_bytes)
    if b"\x00" in raw:
        return classified(ErrorKind.wrong_kind, path, detail=_BINARY_DETAIL)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return classified(ErrorKind.wrong_kind, path, detail=_BINARY_DETAIL)
    return _finish_script_text(text, path)


def _finish_script_text(text: str, path: Path) -> str | ResultError:
    """Drop at most one leading BOM and validate any ``#!`` line."""
    text = text.removeprefix("\ufeff")
    if (refusal := _check_shebang(text, path)) is not None:
        return refusal
    return text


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
        return encoded.decode("utf-8")
    end = limit
    while end > 0 and (encoded[end] & 0xC0) == 0x80:
        end -= 1
    return encoded[:end].decode("utf-8")
