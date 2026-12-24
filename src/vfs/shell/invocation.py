"""How the host calls a program it runs itself, and what every such program shares.

A program is a coroutine of two values. The :class:`Caller` is the line it runs in: the verbs it
may call, each as the caller, and where a refusal is kept. The :class:`Invocation` is one start:
its words, its directory, and what is known of its standard input. It answers with what it wrote
and its status (:class:`Ran`), with ``None`` to hand its line to the shell's library, or with
:data:`READS` to be handed its standard input and called again.

No program guesses that its input is a list of paths. A program reads one when its line names
it with ``--files-from=FILE``, where ``-`` is standard input (:func:`read_list`), and a list is
lines, each a path (:func:`listed`). The paths a line types and the paths of its list are read
in one place (:func:`named_paths`), which passes each through the path gate.

    async def here(caller: Caller, asked: Invocation) -> Ran:
        out = Out("here")
        out.out(f"{absolute(asked.cwd, '.')}\\n")
        return out.done(0)
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, Protocol

from vfs.deadline import current_verb_ceilings
from vfs.offload import at_the_wall, call_offloaded, offload_pool
from vfs.paths import absolute_from_cwd, resolve_path
from vfs.results import ErrorKind, kind_family
from vfs.results.kinds import KIND_CONTRACTS

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from vfs.authority import Authority
    from vfs.models import Change, EdgeChange, EntryRow, GrepHit
    from vfs.ops import AuthoredProvenance, CaseMode, GrepOutputMode, Rung
    from vfs.paths import ObjectKind
    from vfs.results import Grants, Graph, Outcome, Ranking, ResultError, Rows, Versions
    from vfs.results.execution import ExecStreams

FILES_FROM: Final = "files-from"
"""The long option that names a list of paths; it has no letter."""

FILES_FROM_BYTES: Final = 16 << 20
"""The most bytes of one list of paths. A list is held whole, since one ranking or one walk needs
every path at once; this is a line's default ``output_bytes``, the most one line may print."""

LIST_OFFLOAD_BYTES: Final = 64 << 10
"""The size of a list from which its splitting and gating leave the event loop. Measured at about
22 microseconds a path of 60 bytes, a list under this holds the loop for about 20 milliseconds."""

_LIST_TOO_LONG: Final = f"the list of paths is larger than {FILES_FROM_BYTES >> 20} MiB; narrow the step before it"

_LIST_COLUMNS: Final = frozenset({"content"})
"""The one column a ranged read of a list names: a list is text, and a body of bytes holds none."""

_HOST_ERROR_TABLE: Final[dict[str, tuple[str, str]]] = {
    ErrorKind.not_found: ("not_found", "No such file or directory"),
    ErrorKind.exists: ("exists", "File exists"),
    ErrorKind.not_empty: ("not_empty", "Directory not empty"),
    ErrorKind.permission_denied: ("permission_denied", "Permission denied"),
    ErrorKind.unauthenticated: ("permission_denied", "Permission denied"),
    ErrorKind.read_only: ("permission_denied", "Permission denied"),
    ErrorKind.unsupported: ("unsupported", "Operation not supported"),
    ErrorKind.busy: ("busy", "Device or resource busy"),
    ErrorKind.integrity: ("io", "Input/output error"),
    ErrorKind.unavailable: ("io", "Input/output error"),
    ErrorKind.cross_mount: ("cross_device", "Invalid cross-device link"),
}
"""Dotted-family mapping from router error kind to ``(wire_error_code, strerror_text)`` shared with :func:`reason`."""

_WIRE_HOST_ERROR_TABLE: Final[dict[str, tuple[str, str]]] = {
    **_HOST_ERROR_TABLE,
    ErrorKind.timeout: ("timed_out", "Connection timed out"),
    ErrorKind.budget_exhausted: ("temporarily_unavailable", "Resource temporarily unavailable"),
}
"""Full dotted-family wire mapping including timeouts and non-truncated budget exhaustion."""

_STAT_MISS_KINDS: Final = frozenset({ErrorKind.not_found, ErrorKind.wrong_kind, ErrorKind.invalid})
"""``stat`` refusal kinds treated as ordinary lookup misses rather than line warnings."""

INCOMPLETE: Final = "the answer is incomplete"
"""What a program prints before a verb's own words for an answer that a budget cut short."""

WARNING: Final = "warning"
"""What a program prints before a warning its verb returned that does not cut its answer short."""

Cuts = Literal["trouble", "wall", "limit"]
"""What an answer cut short means to a program. ``trouble``: the program's answer is exact, so any
cut is said and exits 2. ``wall``: the answer is a ranking, so a cut at one of its recall budgets
is said and only the time budget's is trouble; the program itself exits 2 for a cut answer
that holds no row, which cannot say nothing is there. ``limit``: the one cut is the limit the line set
itself, which is not said."""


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
        path: str | None = ...,
        paths: Sequence[str] | None = ...,
        *,
        columns: frozenset[str],
        authority: Authority | None,
        range: tuple[int, int] | None = ...,
    ) -> Rows[EntryRow]: ...

    async def stat(
        self,
        path: str | None = ...,
        paths: Sequence[str] | None = ...,
        *,
        columns: frozenset[str] | None = ...,
        authority: Authority | None,
    ) -> Rows[EntryRow]: ...

    async def versions(
        self,
        path: str | None = ...,
        paths: Sequence[str] | None = ...,
        *,
        after: str | None = ...,
        limit: int | None = ...,
        authority: Authority | None,
    ) -> Versions: ...

    async def ls(
        self,
        path: str,
        /,
        *,
        after: str | None = ...,
        limit: int | None = ...,
        columns: frozenset[str] | None = ...,
        authority: Authority | None,
    ) -> Rows[EntryRow]: ...

    async def glob(
        self,
        pattern: str,
        /,
        *,
        paths: Sequence[str] | None,
        kind: ObjectKind | None,
        max_count: int | None = ...,
        after: str | None = ...,
        limit: int | None = ...,
        columns: frozenset[str] | None = ...,
        authority: Authority | None,
    ) -> Rows[EntryRow]: ...

    async def grep(
        self,
        pattern: str,
        /,
        *,
        paths: Sequence[str] | None,
        globs: tuple[str, ...],
        globs_not: tuple[str, ...],
        case_mode: CaseMode,
        fixed_strings: bool,
        word_regexp: bool,
        invert_match: bool,
        before_context: int,
        after_context: int,
        output_mode: GrepOutputMode,
        max_count: int | None,
        allow_scan: bool,
        authority: Authority | None,
    ) -> Rows[GrepHit]: ...

    async def search(
        self, query: str, /, *, limit: int, paths: Sequence[str] | None, authority: Authority | None
    ) -> Ranking: ...

    async def traverse(
        self,
        method: str,
        path: str | None = ...,
        paths: Sequence[str] | None = ...,
        *,
        depth: int | None,
        edge_types: tuple[str, ...],
        edge_types_not: tuple[str, ...],
        minimal: bool,
        limit: int | None,
        authority: Authority | None,
    ) -> Graph: ...

    async def write(
        self,
        *,
        path: str,
        authority: Authority | None,
        content: str | None = ...,
        data: bytes | None = ...,
        if_absent: bool = ...,
        append: bool = ...,
        executable: bool | None = ...,
    ) -> Rows[Change]: ...

    async def edit(
        self, path: str, old: str, new: str, /, *, replace_all: bool, authority: Authority | None
    ) -> Rows[Change]: ...

    async def mkdir(
        self, path: str, /, *, parents: bool, exist_ok: bool, authority: Authority | None
    ) -> Rows[Change]: ...

    async def delete(self, path: str, /, *, cascade: bool, authority: Authority | None) -> Rows[Change]: ...

    async def copy(
        self, src: str, dest: str, /, *, replace: bool = False, authority: Authority | None
    ) -> Rows[Change]: ...

    async def move(
        self, src: str, dest: str, /, *, replace: bool = False, authority: Authority | None
    ) -> Rows[Change]: ...

    async def chmod(self, path: str, /, *, executable: bool, authority: Authority | None) -> Rows[Change]: ...

    async def mkedge(
        self,
        *,
        source: str,
        target: str,
        edge_type: str,
        provenance: AuthoredProvenance = "system",
        authority: Authority | None,
    ) -> Rows[EdgeChange]: ...

    async def rmedge(
        self, *, source: str, target: str, edge_type: str, authority: Authority | None
    ) -> Rows[EdgeChange]: ...

    async def grant(self, path: str, principal: str, level: Rung, /, *, authority: Authority | None) -> Grants: ...

    async def revoke(self, path: str, principal: str, /, *, authority: Authority | None) -> Grants: ...

    async def grants(self, path: str, /, *, authority: Authority | None) -> Grants: ...

    async def exec_takes_input(
        self,
        path: str,
        args: tuple[str, ...] | list[str] = ...,
        /,
        *,
        authority: Authority | None = ...,
    ) -> bool: ...

    async def exec_streams(
        self,
        path: str,
        args: tuple[str, ...] | list[str] = ...,
        *,
        arguments: dict[str, Any] | None = ...,
        stdin: bytes | None = ...,
        cwd: str = ...,
        env: Mapping[str, str] | None = ...,
        authority: Authority | None = ...,
    ) -> ExecStreams: ...

    def hop_budget(self) -> int:
        """How deeply nested ``exec`` calls may run, the ceiling a line's ``bash FILE`` is held to."""
        ...

    async def _shell_words_held(self, *, authority: Authority) -> frozenset[str] | list[ResultError]:
        """The words vfs ships that *authority* holds at ``read``, by one rights question, or its errors.

        Private on purpose: the shell host alone asks it, once a machine, and it is no verb of the public file system.
        """
        ...

    def keeps_homes(self) -> bool:
        """Whether each named caller has a home beneath ``/home``, which a line's ``HOME`` names."""
        ...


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

    def __init__(self, max_bytes: int | None = None) -> None:
        self.max_bytes = max_bytes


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


def report(
    caller: Caller, out: Out, name: str, result: Outcome, typed: dict[str, str], *, cuts: Cuts = "trouble"
) -> bool:
    """Print each fact of ``result`` as ``name: path: reason`` and keep it; whether one is trouble.

    ``result`` is any verb's answer, read by the envelope alone: its rows are the program's to print.
    An error is trouble. A warning that the answer was cut short is printed too, since the rows
    are then not all there are and a program that dropped it would print a part as the whole.
    ``cuts`` says what such a warning means to the program, as :data:`Cuts` reads. Any other
    warning prints as ``name: warning: reason`` and is no trouble: the rows are the answer, and
    the warning says what the verb could not look at. A note of any other severity is not printed.
    A line printed once is not printed again.
    """
    return report_facts(caller, out, name, result.errors, typed, cuts=cuts)


def report_facts(
    caller: Caller,
    out: Out,
    name: str,
    errors: Sequence[ResultError],
    typed: dict[str, str],
    *,
    cuts: Cuts = "trouble",
) -> bool:
    """Print each error or warning in ``errors`` once and keep it; return whether any is trouble."""
    printed: set[str] = set()
    trouble = False
    for fact in errors:
        cut = cut_short(fact)
        if fact.severity not in ("error", "warning") or (cut and cuts == "limit"):
            continue
        caller.keep(fact)
        where = typed.get(str(fact.path), str(fact.path)) if fact.path is not None else None
        said = reason(fact) if fact.severity == "error" or cut else f"{WARNING}: {reason(fact)}"
        line = f"{name}: {where}: {said}\n" if where is not None else f"{name}: {said}\n"
        if line not in printed:
            out.err(line)
        printed.add(line)
        if fact.severity != "error" and not cut:
            continue
        trouble = trouble or not cut or cuts == "trouble" or at_the_wall(fact)
    return trouble


def cut_short(fact: ResultError) -> bool:
    """Whether ``fact`` warns that a verb's answer stopped at a budget before it was whole."""
    return fact.kind == ErrorKind.truncated and fact.severity == "warning"


def _lookup_host_error(table: Mapping[str, tuple[str, str]], kind: str) -> tuple[str, str] | None:
    """Lookup ``(wire_code, strerror_text)`` for ``kind`` or its nearest dotted parent in ``table``."""
    value = str(kind_family(kind) or kind)
    if value == ErrorKind.truncated:
        return None
    while value not in table and "." in value:
        value = value.rsplit(".", 1)[0]
    return table.get(value)


def host_error_code(kind: str) -> str:
    """The wire host-error code for a refusal of ``kind``: its row, else its nearest parent's, else ``invalid``."""
    entry = _lookup_host_error(_WIRE_HOST_ERROR_TABLE, kind)
    return "invalid" if entry is None else entry[0]


def host_error_message(kind: str) -> str:
    """The Unix ``strerror`` text for a refusal of ``kind``, matching the shell machine's host errors."""
    entry = _lookup_host_error(_WIRE_HOST_ERROR_TABLE, kind)
    return "Invalid argument" if entry is None else entry[1]


def is_stat_miss(kind: str) -> bool:
    """Whether a ``stat`` refusal of ``kind`` is an ordinary lookup miss rather than a line warning."""
    value = str(kind_family(kind) or kind)
    while value not in _STAT_MISS_KINDS and "." in value:
        value = value.rsplit(".", 1)[0]
    return value in _STAT_MISS_KINDS


def reason(fact: ResultError) -> str:
    """A refusal as a Unix tool would word it: ``strerror``'s text where there is one, else the detail.

    An answer cut short reads ``the answer is incomplete:`` and then the verb's own words, which
    name the budget it stopped at and what would shrink the work.
    """
    if fact.kind == ErrorKind.wrong_kind:
        return "Is a directory" if (fact.data or {}).get("kind") == "directory" else "Not a directory"
    if fact.path is not None:
        entry = _lookup_host_error(_HOST_ERROR_TABLE, fact.kind)
        if entry is not None:
            return entry[1]
    contract = KIND_CONTRACTS.get(fact.kind)
    detail = fact.message.removeprefix(f"{contract.phrase}: " if contract is not None else "")
    return f"{INCOMPLETE}: {detail}" if fact.kind == ErrorKind.truncated else detail


def quoted(word: str) -> str:
    """``word`` between the curly quotes GNU's tools print around a word of the line they name."""
    return f"\N{LEFT SINGLE QUOTATION MARK}{word}\N{RIGHT SINGLE QUOTATION MARK}"


# ---------------------------------------------------------------------------
# Paths, and a list of them
# ---------------------------------------------------------------------------


def absolute(cwd: str, path: str) -> str:
    """``path`` as an absolute vfs path, read from ``cwd`` as the machine reads it."""
    return absolute_from_cwd(cwd, path)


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


class Named(NamedTuple):
    """One path a line names: as the line or its list wrote it, and what the path gate made of it."""

    written: str
    path: str | None
    """The canonical path, or ``None`` for a path the gate refuses."""
    refusal: str | None
    """The gate's reason for a refused path."""


def gathered(typed: Sequence[str], data: bytes | None, cwd: str) -> list[Named]:
    """The paths a line names, in order: its typed operands, then the paths of its list ``data``.

    A listed path that repeats a typed one is dropped. Each path then passes the path gate, which
    never raises, so no verb is handed a path its model refuses. This is the whole of the work
    that grows with a list before a verb is called, and it touches nothing but its arguments, so
    :func:`named_paths` can run it on a worker.
    """
    pairs = [(absolute(cwd, path), path) for path in typed]
    if data is not None:
        seen = {path for path, _ in pairs}
        pairs.extend(pair for pair in listed(data, cwd) if pair[0] not in seen)
    named: list[Named] = []
    for path, written in pairs:
        resolved = resolve_path(path)
        refused = resolved.path is None
        named.append(Named(written, None if refused else str(resolved.path), str(resolved.error) if refused else None))
    return named


async def named_paths(
    caller: Caller, name: str, asked: Invocation, typed: Sequence[str], source: str | None
) -> list[Named] | Ran | Reads:
    """The paths a program looks at, as :func:`gathered` reads them, with its list read from ``source``.

    A list of :data:`LIST_OFFLOAD_BYTES` or more is split and gated in one hop to the process
    pool, so a long list does not hold the event loop against every other caller. The work is
    pure Python, which holds the interpreter in turns; a kernel in the engine is the direction.
    """
    data: bytes | None = None
    if source is not None:
        read = await read_list(caller, name, asked, source)
        if not isinstance(read, bytes):
            return read
        data = read
    work = partial(gathered, typed, data, asked.cwd)
    paths = work() if data is None or len(data) < LIST_OFFLOAD_BYTES else await call_offloaded(offload_pool(), work)
    if (item_cap := current_verb_ceilings().batch_items) is not None and len(paths) > item_cap:
        return Ran(((2, f"{name}: path list exceeds {item_cap}-item wire limit\n".encode()),), 2)
    return paths


async def read_list(caller: Caller, name: str, asked: Invocation, source: str) -> bytes | Ran | Reads:
    """The bytes of the list ``source`` names, which :func:`listed` reads as paths.

    ``-`` is standard input: a program that has not been handed it answers :class:`Reads`, before
    any verb is called. Any other source is a file, read as the caller with one ``read`` of the
    bound and one byte; a refusal names the source as the line wrote it, whatever path the verb
    refused. A list past :data:`FILES_FROM_BYTES` ends the program.
    """
    if source == "-":
        if asked.stdin is None:
            return Reads(max_bytes=FILES_FROM_BYTES)
        data = asked.stdin
    else:
        result = await caller.fs.read(
            absolute(asked.cwd, source),
            columns=_LIST_COLUMNS,
            authority=caller.authority,
            range=(0, FILES_FROM_BYTES + 1),
        )
        failures = [fact for fact in result.errors if fact.severity == "error"]
        for fact in failures:
            caller.keep(fact)
        if failures:
            return Ran(((2, f"{name}: {source}: {reason(failures[0])}\n".encode()),), 2)
        content = result.rows[0].content if result.rows else None
        if content is None:
            return Ran(((2, f"{name}: {source}: not a text file\n".encode()),), 2)
        data = content.encode()
    if len(data) > FILES_FROM_BYTES:
        return Ran(((2, f"{name}: {_LIST_TOO_LONG}\n".encode()),), 2)
    return data
