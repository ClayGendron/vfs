"""The caller's files as a program reads them: each file call that needs the store is one verb, called as the caller.

wasiverse serves a program's file calls by asking one object, and :class:`CallerFiles` is that object. It is
mounted once, at ``/``, so a program's path is the caller's path:

    files = CallerFiles(fs, authority, charge=charge)
    done = await shared_wasiverse().run_async("jq", [".a", "/work/d.json"], mounts=[caller_mount(files)])

An open for reading is one ``read`` of the file's first window, a window being the :data:`WINDOW_BYTES` that one
``read`` fetches. A read outside the window held is one ``read`` of the window that holds it, a listing one ``ls``
for each page, and an open of a folder or a question about a path one ``stat``. Every other call is answered from
memory. Each verb is awaited in the task and the context the file call arrives in, so its policy step and its
row of the call log are beneath the call that runs the program.

A program sees what its caller's verbs show, and of a refusal it sees one errno, from :data:`ERRNO_OF`. An absent
file and one the caller holds nothing at are both ``ENOENT``. A file that changed since it was opened answers
``ESTALE``, so no program reads a body mixed from two versions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import count
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Literal

import wasiverse
from wasiverse import Errno, Stat

from vfs.paths import MAX_PATH_LENGTH, MAX_SEGMENT_LENGTH, TRASH_VIEW, Path, byte_length, normalize_path
from vfs.result_errors import ErrorKind, classified, kind_family
from vfs.shell.host_components import RefusalLog
from vfs.shell.invocation import is_stat_miss

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from vfs.authority import Authority
    from vfs.models import EntryRow
    from vfs.result_errors import ResultError
    from vfs.shell.invocation import Router
    from vfs.vid import Vid

WINDOW_BYTES: Final = 1 << 20
"""The bytes of a file one ``read`` fetches: most files whole, and a long one a piece at a time."""

HELD_WINDOWS: Final = 4
"""The windows one run holds at once, however many files it opens; past it the one used least recently goes."""

READ_COLUMNS: Final = frozenset({"content", "source", "size_bytes", "version", "content_hash", "updated_at"})
"""What an open for reading asks of a file, and a later window of a text file; ``vid`` comes with ``version``."""

DATA_COLUMNS: Final = READ_COLUMNS - {"content"} | {"data"}
"""What a window of a bytes file asks for."""

STAT_COLUMNS: Final = frozenset({"path", "kind", "size_bytes", "updated_at"})
"""What a question about a path, or an open of a folder, asks for."""

LIST_COLUMNS: Final = frozenset({"path", "kind"})
"""What a page of a listing asks of each row."""

ERRNO_OF: Final[Mapping[ErrorKind, Errno]] = MappingProxyType(
    {
        ErrorKind.not_found: Errno.ENOENT,
        ErrorKind.wrong_kind: Errno.ENOTDIR,
        ErrorKind.unauthenticated: Errno.EACCES,
        ErrorKind.permission_denied: Errno.EACCES,
        ErrorKind.policy_denied: Errno.EACCES,
        ErrorKind.invalid: Errno.EINVAL,
        ErrorKind.unindexable_pattern: Errno.EINVAL,
        ErrorKind.syntax: Errno.EINVAL,
        ErrorKind.unaddressable: Errno.ENAMETOOLONG,
        ErrorKind.unsupported: Errno.ENOTSUP,
        ErrorKind.unrecognized: Errno.ENOSYS,
        ErrorKind.conflict: Errno.ESTALE,
        ErrorKind.changed: Errno.ESTALE,
        ErrorKind.timeout: Errno.ETIMEDOUT,
        ErrorKind.cancelled: Errno.ECANCELED,
        ErrorKind.budget_exhausted: Errno.EIO,
        ErrorKind.truncated: Errno.EIO,
        ErrorKind.authority_budget: Errno.EIO,
        ErrorKind.unavailable: Errno.EIO,
        ErrorKind.backend_unavailable: Errno.EIO,
        ErrorKind.schema_mismatch: Errno.EIO,
        ErrorKind.integrity: Errno.EIO,
        ErrorKind.program_unavailable: Errno.EIO,
        ErrorKind.internal: Errno.EIO,
        ErrorKind.replayed: Errno.EIO,
    }
)
"""The errno of each kind of refusal a read can meet; :func:`errno_of` gives two of them a second errno."""

WRITE_KINDS: Final = frozenset(
    {
        ErrorKind.exists,
        ErrorKind.not_empty,
        ErrorKind.read_only,
        ErrorKind.busy,
        ErrorKind.cross_mount,
        ErrorKind.in_doubt,
    }
)
"""The kinds only a change answers, which have no errno of their own while a program changes nothing."""

_EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)
_MICROSECOND: Final = timedelta(microseconds=1)
# The greatest character there is: a key of a folder and this lies past every path in the folder.
_LAST: Final = "\U0010ffff"


# ---------------------------------------------------------------------------
# What a program is told
# ---------------------------------------------------------------------------


def errno_of(fact: ResultError, path: str) -> Errno:
    """The errno a program is given for *fact*, the refusal of a verb asked of *path*, and all it is given.

    A wrong kind is ``EISDIR`` where the refusal says a directory is there, and otherwise ``ENOTDIR``. Input
    refused as invalid is ``ENAMETOOLONG`` where the path, or a name in it, is longer than vfs takes. A kind
    with no row in :data:`ERRNO_OF`, and one that is not known at all, is ``EIO``.
    """
    family = kind_family(fact.kind)
    if _names_a_directory(fact):
        return Errno.EISDIR
    errno = Errno.EIO if family is None else ERRNO_OF.get(family, Errno.EIO)
    return Errno.ENAMETOOLONG if errno is Errno.EINVAL and _is_too_long(path) else errno


def mtime_ns(stamp: datetime | None) -> int:
    """*stamp* in nanoseconds since 1970 UTC, and 0 for no time or an earlier one, which wasiverse takes as a fault."""
    if stamp is None:
        return 0
    utc = stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)
    return max(0, (utc - _EPOCH) // _MICROSECOND * 1000)


# ---------------------------------------------------------------------------
# The provider of one run
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class OpenHandle:
    """One open file or folder of a run: what its open saw, and the one window of it held now, empty once dropped."""

    path: str
    kind: Literal["file", "dir"]
    size: int = 0
    mtime_ns: int = 0
    version: int | None = None
    vid: Vid | None = None
    content_hash: str | None = None
    source: str | None = None
    window: bytes = b""
    window_start: int = 0

    def holds(self, offset: int) -> bool:
        """Whether the byte at *offset* is in the window."""
        return self.window_start <= offset < self.window_start + len(self.window)

    @property
    def stat(self) -> Stat:
        """The facts the open saw, which stand for as long as it is open."""
        return Stat(self.kind, self.size, self.mtime_ns)


class CallerFiles:
    """The files of one caller, for one run of a program, which wasiverse asks by open handle.

    ``router`` is what each verb is called on, the file system or a session's guard, and ``authority`` is
    whom each is called as. ``windows`` is what each window after an open's first is read from, and is
    ``router`` when it is not given. Through a guard a ``read`` leaves its session a stamp of the version
    it answered, and a later window that finds another version is refused to the program, so a session's
    provider is handed the file system itself there.

    ``charge`` is called once before each verb call and never otherwise. An ``Errno`` it returns is the
    file call's answer, and the verb is not called.

    A run is remembered by its open handles and at most :data:`HELD_WINDOWS` windows. A second open, a
    second question and a second listing each ask again, so a change of rights is met at the next call.

    Every refusal is returned as an ``Errno`` and none is raised, so wasiverse records a fault only where
    vfs itself broke. The four methods that may call a verb are coroutines. Every other is a plain function,
    since wasiverse closes a cancelled run's handles from code that cannot wait.
    """

    def __init__(
        self,
        router: Router,
        authority: Authority,
        *,
        charge: Callable[[], Errno | None],
        windows: Router | None = None,
    ) -> None:
        self._router = router
        self._windows = router if windows is None else windows
        self._authority = authority
        self._charge = charge
        self._refused_reads = RefusalLog()
        self._numbers = count(1)
        self._handles: dict[int, OpenHandle] = {}
        # The handles that hold a window, the one used least recently first.
        self._holding: dict[int, None] = {}

    @property
    def evidence(self) -> list[ResultError]:
        """The refusals worth telling the caller, each once and as a warning, as a shell line keeps its own.

        A refused ``read`` or ``ls`` is kept, and a file that changed while it was open. A ``stat`` that found
        nothing is not, since a program asks after many paths that need not be there.
        """
        return self._refused_reads.evidence

    # -------------------------------------------------------------------
    # Open files
    # -------------------------------------------------------------------

    async def open(
        self,
        path: str,
        *,
        folder_only: bool,
        follow_symlinks: bool,
        create: bool,
        exclusive: bool,
        truncate: bool,
        access: str,
        append: bool,
    ) -> tuple[int, Stat] | Errno:
        """A handle on the file or folder at *path*: one ``read`` of the first window, or one ``stat`` of a folder.

        A program that opens a folder without saying so learns that it is one from the ``read``'s refusal,
        and from one ``stat`` more where the refusal does not say. An open to change anything is ``EROFS``.
        """
        if create or exclusive or truncate or append or access != "ro":
            return Errno.EROFS
        if folder_only:
            return await self._open_folder(path)
        if (spent := self._charge()) is not None:
            return spent
        result = await self._router.read(path, columns=READ_COLUMNS, range=(0, WINDOW_BYTES), authority=self._authority)
        if result.failures:
            return await self._open_refused(path, result.failures[0])
        opened = _opened_file(path, result.rows[0])
        return Errno.EIO if opened is None else self._handed(opened)

    async def read_at(self, handle: int, offset: int, max_bytes: int) -> bytes | Errno:
        """At most *max_bytes* from *offset*, to the end of the window that holds it, fetched if it is not held.

        A program asks again after a short answer. An empty one says the file ends, so it is given at or past
        the end alone.
        """
        opened = self._handles.get(handle)
        if opened is None:
            return Errno.EBADF
        if opened.kind == "dir":
            return Errno.EISDIR
        if offset >= opened.size:
            return b""
        if not opened.holds(offset) and (refusal := await self._fetch(opened, offset)) is not None:
            return refusal
        self._hold(handle)
        start = offset - opened.window_start
        return opened.window[start : start + max_bytes]

    def stat_handle(self, handle: int) -> Stat | Errno:
        """The facts the open saw, with no verb."""
        opened = self._handles.get(handle)
        return Errno.EBADF if opened is None else opened.stat

    def set_flags(self, handle: int, *, append: bool = False, nonblock: bool = False) -> Errno | None:
        """Nothing: neither flag changes how a file is read."""
        return None if handle in self._handles else Errno.EBADF

    def sync(self, handle: int, *, data_only: bool = False) -> Errno | None:
        """Nothing: a file open to read has nothing to save."""
        return None if handle in self._handles else Errno.EBADF

    def close(self, handle: int, *, commit: bool = True) -> Errno | None:
        """Forget the handle and its window."""
        self._holding.pop(handle, None)
        return Errno.EBADF if self._handles.pop(handle, None) is None else None

    # -------------------------------------------------------------------
    # Paths and folders
    # -------------------------------------------------------------------

    async def stat_path(self, path: str, *, follow_symlinks: bool = True) -> Stat | Errno:
        """One ``stat`` of *path*; vfs keeps no links, so following them changes nothing."""
        row = await self._stat(path)
        if isinstance(row, Errno):
            return row
        return Stat(_kind_of(row), row.size_bytes or 0, mtime_ns(row.updated_at))

    async def readdir_page(
        self, handle: int, cursor: str | None = None, max_entries: int = 256
    ) -> tuple[list[tuple[str, str]], str | None] | Errno:
        """One page of a folder's names and kinds, by one ``ls``, and the cursor of the next page.

        A listing that a budget cut short is ``EIO``, since a program sees no warning and would take it as
        whole. ``/trash`` lists what was deleted at every depth, and is given as a tree, each name once: the
        names a later row may lie beneath travel in the cursor. A page left with no name is passed over
        while more follow, because wasiverse ends a listing there.
        """
        opened = self._handles.get(handle)
        if opened is None:
            return Errno.EBADF
        if opened.kind == "file":
            return Errno.ENOTDIR
        folder = normalize_path(opened.path)
        carried = [""] if cursor is None else cursor.split("\0")
        after, given = carried[0], carried[1:]
        while True:
            if (spent := self._charge()) is not None:
                return spent
            page = await self._router.ls(
                opened.path, after=after or None, limit=max_entries, columns=LIST_COLUMNS, authority=self._authority
            )
            if page.failures:
                return self._refused(page.failures[0], opened.path)
            if any(row.path == folder for row in page.rows):
                return Errno.ENOTDIR
            if page.next_after is None and (cut := _cut_short(page.errors)) is not None:
                self._refused_reads.keep(cut)
                return Errno.EIO
            names = [_child(folder, row) for row in page.rows]
            if folder == TRASH_VIEW:
                names = _named_first(names, given)
            if page.next_after is None:
                return names, None
            after = _resumed(folder, str(page.next_after))
            if names:
                return names, "\0".join((after, *given))

    def readlink(self, request: Mapping[str, Any]) -> Errno:
        """``EINVAL`` for every path: none is a link, and one answer for all says nothing of what is there."""
        return Errno.EINVAL

    # -------------------------------------------------------------------
    # Changes
    # -------------------------------------------------------------------

    def write(self, handle: int, data: bytes, *, offset: int | None = None, append: bool = False) -> Errno:
        """``EROFS``: a program changes nothing."""
        return Errno.EROFS

    def set_size(self, handle: int, size: int) -> Errno:
        """``EROFS``: a program changes nothing."""
        return Errno.EROFS

    def mkdir(self, path: str) -> Errno:
        """``EROFS``: a program changes nothing."""
        return Errno.EROFS

    def remove(self, path: str) -> Errno:
        """``EROFS``: a program changes nothing."""
        return Errno.EROFS

    def rmdir(self, path: str) -> Errno:
        """``EROFS``: a program changes nothing."""
        return Errno.EROFS

    def rename(self, old_path: str, new_path: str) -> Errno:
        """``EROFS``: a program changes nothing."""
        return Errno.EROFS

    # -------------------------------------------------------------------
    # Internal helpers
    # -------------------------------------------------------------------

    async def _open_folder(self, path: str) -> tuple[int, Stat] | Errno:
        """A handle on the folder at *path*, by one ``stat``; ``ENOTDIR`` for anything else there."""
        row = await self._stat(path)
        if isinstance(row, Errno):
            return row
        if row.kind != "directory":
            return Errno.ENOTDIR
        return self._handed(OpenHandle(path, "dir", mtime_ns=mtime_ns(row.updated_at)))

    async def _open_refused(self, path: str, fact: ResultError) -> tuple[int, Stat] | Errno:
        """What an open answers when its ``read`` was refused: a handle after all, where a folder is there."""
        if _names_a_directory(fact):
            return self._handed(OpenHandle(path, "dir"))
        if kind_family(fact.kind) is ErrorKind.wrong_kind and "kind" not in (fact.data or {}):
            answer = await self._open_folder(path)
            if isinstance(answer, Errno):
                self._refused_reads.keep(fact)
            return answer
        return self._refused(fact, path)

    async def _stat(self, path: str) -> EntryRow | Errno:
        """The row of one charged ``stat``, or the errno of its refusal, kept unless it is a plain miss."""
        if (spent := self._charge()) is not None:
            return spent
        result = await self._router.stat(path, columns=STAT_COLUMNS, authority=self._authority)
        if not result.failures:
            return result.rows[0]
        fact = result.failures[0]
        return errno_of(fact, path) if is_stat_miss(fact.kind) else self._refused(fact, path)

    async def _fetch(self, opened: OpenHandle, offset: int) -> Errno | None:
        """Replace the window with the one that holds *offset*, of the version the open saw, or say why not.

        A window starts at a multiple of its size, so a file read backward is not fetched again at each step.
        """
        if (spent := self._charge()) is not None:
            return spent
        columns = DATA_COLUMNS if opened.source == "bytes" else READ_COLUMNS
        asked = (offset - offset % WINDOW_BYTES, WINDOW_BYTES)
        result = await self._windows.read(opened.path, columns=columns, range=asked, authority=self._authority)
        if result.failures:
            fact = result.failures[0]
            gone = kind_family(fact.kind) in (ErrorKind.not_found, ErrorKind.wrong_kind)
            return self._stale(opened.path) if gone else self._refused(fact, opened.path)
        row = result.rows[0]
        if (row.version, row.content_hash) != (opened.version, opened.content_hash):
            return self._stale(opened.path)
        body, start = _body_of(row) or b"", row.range_start or 0
        if not start <= offset < start + len(body):
            return Errno.EIO
        opened.window, opened.window_start = body, start
        return None

    def _stale(self, path: str) -> Errno:
        fact = classified(ErrorKind.conflict, Path(path), detail="the file changed while it was open")
        return self._refused(fact, path)

    def _refused(self, fact: ResultError, path: str) -> Errno:
        """The errno of a refusal, which is kept as evidence."""
        self._refused_reads.keep(fact)
        return errno_of(fact, path)

    def _handed(self, opened: OpenHandle) -> tuple[int, Stat]:
        """*opened* under a number no handle of this run has had, with its facts."""
        handle = next(self._numbers)
        self._handles[handle] = opened
        if opened.window:
            self._hold(handle)
        return handle, opened.stat

    def _hold(self, handle: int) -> None:
        """Mark the window of *handle* the one used last, and drop the one used least recently past the count."""
        self._holding.pop(handle, None)
        self._holding[handle] = None
        if len(self._holding) > HELD_WINDOWS:
            oldest = next(iter(self._holding))
            del self._holding[oldest]
            self._handles[oldest].window = b""


def caller_mount(files: CallerFiles) -> wasiverse.Mount:
    """The one mount of a run: *files* at ``/``, read-only, so a program's path is the caller's."""
    return wasiverse.Mount(files, "/", writable=False)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _names_a_directory(fact: ResultError) -> bool:
    """Whether *fact* refuses a verb because a directory is at the path, and says so."""
    return kind_family(fact.kind) is ErrorKind.wrong_kind and (fact.data or {}).get("kind") == "directory"


def _is_too_long(path: str) -> bool:
    """Whether *path*, or a name in it, is longer than vfs takes, measured as vfs spells it."""
    whole = normalize_path(path)
    return byte_length(whole) > MAX_PATH_LENGTH or any(
        byte_length(name) > MAX_SEGMENT_LENGTH for name in whole.split("/")
    )


def _opened_file(path: str, row: EntryRow) -> OpenHandle | None:
    """The handle of the file whose first window is *row*, or ``None`` where its size cannot be told."""
    window, start = _body_of(row), row.range_start or 0
    size = row.size_bytes
    if size is None:
        # A body with no size and no known end would be shown cut short, or as empty.
        if row.source == "bytes" or (window is not None and len(window) >= WINDOW_BYTES):
            return None
        size = 0 if window is None else start + len(window)
    return OpenHandle(
        path=path,
        kind="file",
        size=size,
        mtime_ns=mtime_ns(row.updated_at),
        version=row.version,
        vid=row.vid,
        content_hash=row.content_hash,
        source=row.source,
        window=window or b"",
        window_start=start,
    )


def _body_of(row: EntryRow) -> bytes | None:
    """The stored bytes *row* carries: a bytes file's ``data``, and any other's ``content`` as UTF-8."""
    if row.source == "bytes":
        return row.data
    return None if row.content is None else row.content.encode()


def _kind_of(row: EntryRow) -> Literal["file", "dir"]:
    return "dir" if row.kind == "directory" else "file"


def _cut_short(errors: Iterable[ResultError]) -> ResultError | None:
    """The fact that says a budget cut a listing short, if there is one."""
    return next((fact for fact in errors if kind_family(fact.kind) is ErrorKind.truncated), None)


def _below(folder: str, path: str) -> tuple[str, bool]:
    """The first name of *path* below *folder*, and whether the path goes deeper than that name."""
    name, _, deeper = path[len(folder.rstrip("/")) + 1 :].partition("/")
    return name, bool(deeper)


def _child(folder: str, row: EntryRow) -> tuple[str, str]:
    """The name of *row* below *folder* and its kind, a directory where the row lies deeper than that name."""
    name, deeper = _below(folder, str(row.path))
    return name, "dir" if deeper else _kind_of(row)


def _named_first(names: Iterable[tuple[str, str]], given: list[str]) -> list[tuple[str, str]]:
    """Those of *names*, in path order, that are met for the first time.

    ``/src`` and ``/src/old.py`` do not stand together in that order, since ``/src-old`` and ``/src.txt`` lie
    between them. *given* holds the names met that begin the last one, the only ones that can come again, and
    is changed as they pass.
    """
    first: list[tuple[str, str]] = []
    for name, kind in names:
        while given and not name.startswith(given[-1]):
            given.pop()
        if name not in given:
            given.append(name)
            first.append((name, kind))
    return first


def _resumed(folder: str, key: str) -> str:
    """The key a listing goes on from: *key*, or one past all that lies below the name it is beneath."""
    name, deeper = _below(folder, key)
    return f"{folder.rstrip('/')}/{name}/{_LAST}" if deeper else key
