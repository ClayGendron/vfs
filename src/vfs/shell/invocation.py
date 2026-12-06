"""How the host calls a program it runs itself, and what every such program shares.

A program is a coroutine of two values. The :class:`Caller` is the line it runs in: the verbs it
may call, each as the caller, and where a refusal is kept. The :class:`Invocation` is one start:
its words, its directory, and what is known of its standard input. It answers with what it wrote
and its status (:class:`Ran`), with ``None`` to hand its line to the shell's library, or with
:data:`READS` to be handed its standard input and called again.

No program guesses that its input is a list of paths. A program reads one when its line names
it with ``--files-from=FILE``, where ``-`` is standard input (:func:`read_list`), and a list is
lines, each a path (:func:`listed`).

    async def here(caller: Caller, asked: Invocation) -> Ran:
        out = Out("here")
        out.out(f"{absolute(asked.cwd, '.')}\\n")
        return out.done(0)
"""

from __future__ import annotations

import posixpath
from typing import TYPE_CHECKING, Final, NamedTuple, Protocol

from vfs.results import ErrorKind
from vfs.results.kinds import KIND_CONTRACTS

if TYPE_CHECKING:
    from vfs.authority import Authority
    from vfs.models import Observation
    from vfs.ops import CaseMode, GrepOutputMode, Rung
    from vfs.paths import ObjectKind
    from vfs.results import Result, ResultError

FILES_FROM: Final = "files-from"
"""The long option that names a list of paths; it has no letter."""

FILES_FROM_BYTES: Final = 16 << 20
"""The most bytes of one list of paths. A list is held whole, since one ranking or one walk needs
every path at once; this is a line's default ``output_bytes``, the most one line may print."""

_LIST_TOO_LONG: Final = f"the list of paths is larger than {FILES_FROM_BYTES >> 20} MiB; narrow the step before it"

_LIST_COLUMNS: Final = frozenset({"content"})
"""The one column a ranged read of a list names: a list is text, and a body of bytes holds none."""

_UNIX_ERRORS: Final[dict[str, str]] = {
    ErrorKind.not_found: "No such file or directory",
    ErrorKind.permission_denied: "Permission denied",
    ErrorKind.unauthenticated: "Permission denied",
    ErrorKind.read_only: "Permission denied",
    ErrorKind.exists: "File exists",
    ErrorKind.not_empty: "Directory not empty",
}
"""The ``strerror`` text a refusal reads as, by its kind."""


# ---------------------------------------------------------------------------
# What a program is called with
# ---------------------------------------------------------------------------


class Router(Protocol):
    """The verbs a line can reach, each called with the caller's authority.

    The router (:class:`~vfs.AsyncVirtualFileSystem`) is one; the shell names only the verbs, so it
    sits beneath the router and imports nothing above it.
    """

    async def read(
        self,
        path: str,
        /,
        *,
        columns: frozenset[str],
        authority: Authority | None,
        range: tuple[int, int] | None = ...,
    ) -> Result: ...

    async def stat(
        self, path: str | None = ..., observations: list[Observation] | None = ..., *, authority: Authority | None
    ) -> Result: ...

    async def ls(self, path: str, /, *, authority: Authority | None) -> Result: ...

    async def glob(
        self,
        pattern: str,
        /,
        *,
        paths: tuple[str, ...],
        kind: ObjectKind | None,
        max_count: int | None,
        authority: Authority | None,
    ) -> Result: ...

    async def grep(
        self,
        pattern: str,
        /,
        *,
        paths: tuple[str, ...],
        globs: tuple[str, ...],
        globs_not: tuple[str, ...],
        case_mode: CaseMode,
        fixed_strings: bool,
        output_mode: GrepOutputMode,
        allow_scan: bool,
        authority: Authority | None,
    ) -> Result: ...

    async def search(
        self, query: str, /, *, limit: int, paths: tuple[str, ...], authority: Authority | None
    ) -> Result: ...

    async def traverse(
        self,
        method: str,
        path: str | None = ...,
        observations: list[Observation] | None = ...,
        *,
        depth: int | None,
        edge_types: tuple[str, ...],
        edge_types_not: tuple[str, ...],
        minimal: bool,
        limit: int | None,
        authority: Authority | None,
    ) -> Result: ...

    async def write(
        self,
        *,
        path: str,
        authority: Authority | None,
        content: str | None = ...,
        data: bytes | None = ...,
        if_absent: bool = ...,
        append: bool = ...,
    ) -> Result: ...

    async def edit(
        self, path: str, old: str, new: str, /, *, replace_all: bool, authority: Authority | None
    ) -> Result: ...

    async def mkdir(self, path: str, /, *, parents: bool, exist_ok: bool, authority: Authority | None) -> Result: ...

    async def delete(self, path: str, /, *, cascade: bool, authority: Authority | None) -> Result: ...

    async def copy(self, src: str, dest: str, /, *, authority: Authority | None) -> Result: ...

    async def move(self, src: str, dest: str, /, *, authority: Authority | None) -> Result: ...

    async def mkedge(self, *, source: str, target: str, edge_type: str, authority: Authority | None) -> Result: ...

    async def rmedge(self, *, source: str, target: str, edge_type: str, authority: Authority | None) -> Result: ...

    async def grant(self, path: str, principal: str, level: Rung, /, *, authority: Authority | None) -> Result: ...

    async def revoke(self, path: str, principal: str, /, *, authority: Authority | None) -> Result: ...

    async def grants(self, path: str, /, *, authority: Authority | None) -> Result: ...


class Caller(Protocol):
    """The line a program runs in: the router, the caller's authority, and where refusals are kept."""

    @property
    def fs(self) -> Router: ...

    @property
    def authority(self) -> Authority: ...

    def keep(self, fact: ResultError) -> None: ...


class Invocation(NamedTuple):
    """One start of a program: its words, its directory, and what is known of its standard input.

    ``piped`` says the input is directly connected to the command: it is a pipeline's stage after
    the first, or redirects its own input. ``stdin`` is ``None`` until the program has answered
    :data:`READS`; the host then calls it again with the bytes it gathered.
    """

    words: list[str]
    cwd: str
    piped: bool
    stdin: bytes | None


# ---------------------------------------------------------------------------
# What a program answers
# ---------------------------------------------------------------------------


class Ran(NamedTuple):
    """What a program wrote, a stream and its bytes in the order written, and its exit status."""

    writes: tuple[tuple[int, bytes], ...]
    status: int


class Reads:
    """The answer of a program that needs its standard input before it can run: :data:`READS`."""


READS: Final = Reads()
"""What a program started with no input answers, before it calls any verb, to be handed its input."""


class Out:
    """A program's writes in order, a run of one stream kept as one write."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._writes: list[tuple[int, bytearray]] = []

    def out(self, text: str) -> None:
        self._write(1, text)

    def err(self, text: str) -> None:
        self._write(2, text)

    def done(self, status: int) -> Ran:
        return Ran(tuple((stream, bytes(chunk)) for stream, chunk in self._writes), status)

    def _write(self, stream: int, text: str) -> None:
        if self._writes and self._writes[-1][0] == stream:
            self._writes[-1][1].extend(text.encode())
        else:
            self._writes.append((stream, bytearray(text.encode())))


def report(caller: Caller, out: Out, name: str, result: Result, typed: dict[str, str]) -> bool:
    """Print each error of ``result`` as ``name: path: reason`` and keep it; whether there was one."""
    failures = [error for error in result.errors if error.severity == "error"]
    for fact in failures:
        caller.keep(fact)
        where = typed.get(str(fact.path), str(fact.path)) if fact.path is not None else None
        out.err(f"{name}: {where}: {reason(fact)}\n" if where is not None else f"{name}: {reason(fact)}\n")
    return bool(failures)


def reason(fact: ResultError) -> str:
    """A refusal as a Unix tool would word it: ``strerror``'s text where there is one, else the detail."""
    if fact.kind == ErrorKind.wrong_kind:
        return "Is a directory" if (fact.data or {}).get("kind") == "directory" else "Not a directory"
    if fact.path is not None and fact.kind in _UNIX_ERRORS:
        return _UNIX_ERRORS[fact.kind]
    contract = KIND_CONTRACTS.get(fact.kind)
    return fact.message.removeprefix(f"{contract.phrase}: " if contract is not None else "")


def quoted(word: str) -> str:
    """``word`` between the curly quotes GNU's tools print around a word of the line they name."""
    return f"\N{LEFT SINGLE QUOTATION MARK}{word}\N{RIGHT SINGLE QUOTATION MARK}"


# ---------------------------------------------------------------------------
# Paths, and a list of them
# ---------------------------------------------------------------------------


def absolute(cwd: str, path: str) -> str:
    """``path`` as an absolute vfs path, read from ``cwd`` as the machine reads it."""
    return "/" + posixpath.normpath(posixpath.join(cwd, path)).lstrip("/")


def listed(data: bytes, cwd: str) -> list[tuple[str, str]]:
    """The paths of a list: each made absolute from ``cwd``, with the path as the list wrote it.

    A list is lines, and the path of a line is its text before the first tab, so a program that
    prints a path and then other fields feeds the next step unchanged. A line whose path is empty
    is skipped, and a path seen before is dropped, the first-seen order kept. The path gate
    refuses a newline and a tab in a path, so neither can be misread. Bytes that are not UTF-8
    are replaced, as a line's output is.
    """
    paths: dict[str, str] = {}
    for line in data.decode(errors="replace").split("\n"):
        written = line.partition("\t")[0]
        if written:
            paths.setdefault(absolute(cwd, written), written)
    return list(paths.items())


async def read_list(caller: Caller, name: str, asked: Invocation, source: str) -> list[tuple[str, str]] | Ran | Reads:
    """The paths of the list ``source`` names, as :func:`listed` reads them.

    ``-`` is standard input: a program that has not been handed it answers :data:`READS`, before
    any verb is called. Any other source is a file, read as the caller with one ``read`` of the
    bound and one byte. A list past :data:`FILES_FROM_BYTES` ends the program.
    """
    if source == "-":
        if asked.stdin is None:
            return READS
        data = asked.stdin
    else:
        path = absolute(asked.cwd, source)
        result = await caller.fs.read(
            path, columns=_LIST_COLUMNS, authority=caller.authority, range=(0, FILES_FROM_BYTES + 1)
        )
        out = Out(name)
        if report(caller, out, name, result, {path: source}):
            return out.done(2)
        content = result.observations[0].content if result.observations else None
        if content is None:
            return Ran(((2, f"{name}: {source}: not a text file\n".encode()),), 2)
        data = content.encode()
    if len(data) > FILES_FROM_BYTES:
        return Ran(((2, f"{name}: {_LIST_TOO_LONG}\n".encode()),), 2)
    return listed(data, asked.cwd)
