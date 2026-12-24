"""Stored-script loading and validation for ``exec`` and ``bash``/``sh``: bounded reads and checks.

A stored file is validated in strict order — executable bit, source budget,
body kind, and ``#!`` line — so an unexecutable file always answers
``permission_denied`` (126) regardless of size, and an oversized binary or
script answers ``budget_exhausted`` (137) before decoding.

A ``#!`` line that names another program than the shell is answered as a
:class:`FirstLine`: the name, and the refusals the file system gives where no
word of that name is served, or where the line may not start it so.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from vfs.results import ErrorKind, ResultError, classified
from vfs.results.execution import shown_text
from vfs.steps import INT_CEILING

if TYPE_CHECKING:
    from vfs.authority import Authority
    from vfs.models import EntryRow
    from vfs.paths import Path
    from vfs.shell.invocation import Router

MAX_READ_RANGE: Final = INT_CEILING
"""Longest length a ranged ``read`` accepts; larger ``source_bytes`` budgets clamp here."""

SCRIPT_TEXT_COLUMNS: Final[frozenset[str]] = frozenset({"content", "executable", "source", "size_bytes"})
"""Columns requested on the first ranged read of a stored script."""

SCRIPT_BYTES_COLUMNS: Final[frozenset[str]] = frozenset({"data", "executable", "source", "size_bytes"})
"""Columns requested on the second ranged read when a stored file's source is ``bytes``."""

FIRST_LINE_BYTES: Final = 253
"""Most bytes after ``#!`` in a line that names a program's word: Linux cuts a longer one without saying so."""

_NO_BODY_DETAIL: Final = "cannot execute: the storage returned no body"
_NO_BIT_DETAIL: Final = "the file does not carry the executable bit"
_BINARY_DETAIL: Final = "cannot execute binary file: Exec format error"
_REWRITTEN_DETAIL: Final = "cannot execute: the file changed between reads"
_EMPTY_SHEBANG_DETAIL: Final = "bad interpreter: the #! line names nothing"
_FURTHER_WORD_DETAIL: Final = (
    "bad interpreter: a word after the shell's name on the #! line is not taken; "
    "set the option with set on the next line"
)
_LONG_LINE_DETAIL: Final = f"bad interpreter: the #! line is longer than {FIRST_LINE_BYTES} bytes"
_CARRIAGE_RETURN_DETAIL: Final = (
    "bad interpreter: the #! line ends in a carriage return; save the script with Unix line ends"
)
_OTHER_BLANK_DETAIL: Final = "bad interpreter: the #! line ends in a blank that is no space or tab"
_SHELL_NAMES: Final[frozenset[str]] = frozenset({"bash", "sh"})
_INTERPRETER_LIMIT: Final = 127
_BLANKS: Final = " \t"


# ---------------------------------------------------------------------------
# Reading and checking stored scripts
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FirstLine:
    """What a script's ``#!`` line names where that is not the shell, for the file system to look up."""

    word: str
    """The name to look for, which may be one that no word can have."""
    option: str | None
    """The rest of the line after an interpreter's path, as one word, never split."""
    absent: ResultError
    """The answer where no word of that name runs a program for the caller."""
    misuse: ResultError | None
    """The answer where one does and the line may not start it so."""


def script_read_range(source_bytes: int) -> tuple[int, int]:
    """Return the ``(0, length)`` byte range for reading a stored script under *source_bytes*."""
    return (0, min(source_bytes + 1, MAX_READ_RANGE))


async def read_stored_script(
    router: Router,
    path: Path,
    *,
    source_bytes: int,
    authority: Authority,
    require_executable: bool = True,
    check_shebang: bool = True,
) -> str | FirstLine | list[ResultError]:
    """Fetch and validate a stored script at *path* in one (or two for bytes) bounded ``read`` calls.

    The answer is the text the shell runs, a :class:`FirstLine` for a script its first line gives to another
    program, whose text is dropped, or the errors that stopped the read. ``check_shebang=False`` reads no first
    line, so it answers no :class:`FirstLine`.
    """
    byte_range = script_read_range(source_bytes)
    first = await _fetch_script_row(router, path, SCRIPT_TEXT_COLUMNS, byte_range, authority)
    if isinstance(first, list):
        return first
    checked: str | FirstLine | _NeedBytes | ResultError = _check_first_row(
        first,
        path=path,
        source_bytes=source_bytes,
        require_executable=require_executable,
        check_shebang=check_shebang,
    )
    if isinstance(checked, _NeedBytes):
        second = await _fetch_script_row(router, path, SCRIPT_BYTES_COLUMNS, byte_range, authority)
        if isinstance(second, list):
            return second
        checked = _check_bytes_row(
            second,
            path=path,
            source_bytes=source_bytes,
            require_executable=require_executable,
            check_shebang=check_shebang,
        )
    if isinstance(checked, ResultError):
        return [checked]
    return checked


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


def _check_bit_and_size(
    row: EntryRow, *, path: Path, source_bytes: int, require_executable: bool
) -> ResultError | None:
    """Check executable bit first (when required), then reported ``size_bytes`` against *source_bytes*."""
    if require_executable and row.executable is not True:
        return classified(ErrorKind.permission_denied, path, detail=_NO_BIT_DETAIL)
    if row.size_bytes is not None and row.size_bytes > source_bytes:
        return _too_long(path, source_bytes)
    return None


def _check_first_row(
    row: EntryRow,
    *,
    path: Path,
    source_bytes: int,
    require_executable: bool,
    check_shebang: bool,
) -> str | FirstLine | _NeedBytes | ResultError:
    """Validate the first (text-projected) ``EntryRow``; return ``_NEED_BYTES`` for ``bytes``-sourced rows."""
    if (
        refusal := _check_bit_and_size(row, path=path, source_bytes=source_bytes, require_executable=require_executable)
    ) is not None:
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
    return _finish_script_text(text, path, check_shebang=check_shebang)


def _check_bytes_row(
    row: EntryRow,
    *,
    path: Path,
    source_bytes: int,
    require_executable: bool,
    check_shebang: bool,
) -> str | FirstLine | ResultError:
    """Validate the second (bytes-projected) ``EntryRow`` and decode UTF-8 text."""
    if (
        refusal := _check_bit_and_size(row, path=path, source_bytes=source_bytes, require_executable=require_executable)
    ) is not None:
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
    return _finish_script_text(text, path, check_shebang=check_shebang)


def _finish_script_text(text: str, path: Path, *, check_shebang: bool) -> str | FirstLine | ResultError:
    """Drop at most one leading BOM and optionally read any ``#!`` line."""
    text = text.removeprefix("\ufeff")
    if check_shebang and (named := _check_shebang(text, path)) is not None:
        return named
    return text


def _too_long(path: Path, source_bytes: int) -> ResultError:
    """Build the ``budget_exhausted`` refusal for a script exceeding *source_bytes*."""
    return classified(
        ErrorKind.budget_exhausted,
        path,
        detail=f"source budget of {source_bytes} exceeded",
        data={"budget": "source_bytes", "limit": source_bytes},
    )


def _check_shebang(text: str, path: Path) -> FirstLine | ResultError | None:
    """Read an optional leading ``#!`` line; return ``None`` if the shell may run *text*."""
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
        misuse = _env_misuse(path, tail[0]) if passed or len(tail) > 1 else None
        return _first_line(path, first_line, tail[0], word=tail[0], option=None, misuse=misuse)
    option = first_line.strip(_BLANKS)[len(first) :].strip(_BLANKS)
    misuse = _blank_misuse(path, option) if option != option.rstrip() else None
    return _first_line(path, first_line, first, word=last, option=option or None, misuse=misuse)


def _first_line(
    path: Path, line: str, interpreter: str, *, word: str, option: str | None, misuse: ResultError | None
) -> FirstLine:
    """The :class:`FirstLine` of *line*, whose length is judged before any other *misuse* of it."""
    if len(line.encode("utf-8", errors="surrogatepass")) > FIRST_LINE_BYTES:
        misuse = classified(ErrorKind.wrong_kind, path, detail=_LONG_LINE_DETAIL)
    return FirstLine(word, option, _bad_interpreter(path, interpreter), misuse)


def _blank_misuse(path: Path, option: str) -> ResultError:
    """The refusal of an *option* that ends in a blank which is no space or tab, a carriage return among them.

    A path drops the blanks at the end of a name, so ``awk -f`` and one of them would open the working directory as
    its program, read nothing and exit 0.
    """
    detail = _CARRIAGE_RETURN_DETAIL if option.endswith("\r") else _OTHER_BLANK_DETAIL
    return classified(ErrorKind.wrong_kind, path, detail=detail)


def _env_misuse(path: Path, word: str) -> ResultError:
    """The refusal of an ``env`` line that holds more than *word*, naming the line to write instead."""
    detail = (
        "bad interpreter: env is taken here with the program's name alone; "
        f"for an option write #!/usr/bin/{_shown(word)} <option>"
    )
    return classified(ErrorKind.wrong_kind, path, detail=detail)


def _bad_interpreter(path: Path, interpreter: str) -> ResultError:
    """Format the ``bad interpreter`` refusal of *interpreter*."""
    detail = f"{_shown(interpreter)}: bad interpreter: No such file or directory"
    return classified(ErrorKind.wrong_kind, path, detail=detail)


def _shown(interpreter: str) -> str:
    """*interpreter* bounded to 127 UTF-8 bytes and escaped."""
    return shown_text(_cut_utf8_bytes(interpreter, _INTERPRETER_LIMIT))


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
