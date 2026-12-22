"""The caller's files as a program reads and writes them: each file call that needs the store is one verb of the caller.

wasiverse serves a program's file calls by asking one object, and :class:`CallerFiles` is that object. It is
mounted once, at ``/``, so a program's path is the caller's path:

    files = CallerFiles(fs, authority, charge=charge, hold_bytes=64 << 20)
    done = await shared_wasiverse().run_async("jq", [".a", "/work/d.json"], mounts=[caller_mount(files)])

An open for reading is one ``read`` of the file's first window, a window being the :data:`WINDOW_BYTES` that one
``read`` fetches. A read outside the window held is one ``read`` of the window that holds it, a listing one ``ls``
for each page, and an open of a folder or a question about a path one ``stat``. Each verb is awaited in the task
and the context the file call arrives in, so its policy step and its row of the call log are beneath the call that
runs the program.

**A file is written when it is closed or synced, by one ``write``.** Until then what a program writes is held in
memory, so a file written in a thousand pieces is one new version. A program that is stopped leaves each file it
had closed, and a file still open is as it was: what was held is dropped. A body that a ``write`` was refused for
is never saved, so half a file never replaces a whole one.

**A write never erases a change the program did not see.** The provider remembers the version the run last saw of
each file, and sends it inside the one verb that changes the file. Where another caller changed the file since, the
open, the ``sync`` or the close answers ``ESTALE``, "Stale file handle", and the other caller's text stays. A
program that reads the file again is held to what it then read, and may save. An append is the exception: it is
added whatever came between.

A program sees what its caller's verbs show, and of a refusal it sees one errno, from :data:`ERRNO_OF`. An absent
file and one the caller holds nothing at are both ``ENOENT``. Several programs exit 0 when a close is refused, so
:attr:`CallerFiles.evidence` keeps every change that was refused and every file that was not saved.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import count
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, Protocol, TypeVar

import wasiverse
from wasiverse import Errno, Stat

from vfs.paths import (
    MAX_PATH_LENGTH,
    MAX_SEGMENT_LENGTH,
    Path,
    byte_length,
    is_face_trash_path,
    normalize_path,
)
from vfs.result_errors import ErrorKind, classified, kind_family
from vfs.results import changed_since_read
from vfs.shell.host_components import RefusalLog
from vfs.shell.invocation import is_stat_miss
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence

    from vfs.authority import Authority
    from vfs.models import Change, EntryRow
    from vfs.result_errors import ResultError
    from vfs.results import Rows
    from vfs.shell.invocation import Router
    from vfs.vid import Vid, VidOrAbsent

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

WRITE_STAT_COLUMNS: Final = frozenset(
    {"kind", "size_bytes", "version", "content_hash", "updated_at", "source", "can_write"}
)
"""What an open to write asks of a file, and of the folder a new file is made in; ``vid`` comes with ``version``."""

KIND_COLUMNS: Final = frozenset({"kind", "version"})
"""What a removal asks of a path before it deletes it."""

NULL_DEVICE: Final = "/dev/null"
"""The one device a program may write to: it takes every byte and keeps none."""

HOST_FOLDERS: Final = ("/dev", "/etc", "/proc", "/sys")
"""The folders of a host that programs look in at every start: a file that is not there is no evidence."""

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
        ErrorKind.exists: Errno.EEXIST,
        ErrorKind.not_empty: Errno.ENOTEMPTY,
        ErrorKind.read_only: Errno.EROFS,
        ErrorKind.busy: Errno.EBUSY,
        ErrorKind.cross_mount: Errno.EXDEV,
        ErrorKind.in_doubt: Errno.EIO,
    }
)
"""The errno of each kind of refusal. :func:`errno_of` gives two of them a second errno, and a change that was held
to a version gives ``ESTALE`` where the file it was held to has gone, or a file stands where there was none."""

_EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)
_MICROSECOND: Final = timedelta(microseconds=1)
# The greatest character there is: a key of a folder and this lies past every path in the folder.
_LAST: Final = "\U0010ffff"
# What a change finds where the file it was held to has moved on.
_CAME_BETWEEN: Final = frozenset({ErrorKind.conflict, ErrorKind.changed})
_V = TypeVar("_V")


# ---------------------------------------------------------------------------
# What a provider calls its verbs on
# ---------------------------------------------------------------------------


class ProgramRouter(Protocol):
    """The verbs a program's file calls reach, each called with the caller's authority.

    :class:`~vfs.AsyncVirtualFileSystem` is one, and a session's guard, :class:`~vfs.session_guard.SessionGuard`,
    is another. The changes take the version they are held to, which a shell line's router does not name.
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

    async def write(
        self,
        *,
        path: str,
        content: str | None = ...,
        data: bytes | None = ...,
        if_vid: VidOrAbsent | None = ...,
        append: bool = ...,
        authority: Authority | None,
    ) -> Rows[Change]: ...

    async def mkdir(
        self, path: str, /, *, parents: bool, exist_ok: bool, authority: Authority | None
    ) -> Rows[Change]: ...

    async def delete(
        self, path: str, /, *, cascade: bool, if_vid: VidOrAbsent | None = ..., authority: Authority | None
    ) -> Rows[Change]: ...

    async def move(
        self,
        src: str,
        dest: str,
        /,
        *,
        replace: bool = ...,
        if_vid: VidOrAbsent | None = ...,
        if_dest_vid: VidOrAbsent | None = ...,
        authority: Authority | None,
    ) -> Rows[Change]: ...

    async def copy(
        self,
        src: str,
        dest: str,
        /,
        *,
        replace: bool = ...,
        if_vid: VidOrAbsent | None = ...,
        if_dest_vid: VidOrAbsent | None = ...,
        authority: Authority | None,
    ) -> Rows[Change]: ...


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
# What a run holds open
# ---------------------------------------------------------------------------


class FailedWrite(NamedTuple):
    """Why a file call was refused: the errno the program is given, and the fact its caller is.

    The fact is ``None`` where the run's own count of verb calls refused it, since the run then ends and says so.
    """

    errno: Errno
    fact: ResultError | None


@dataclass(slots=True)
class PendingBody:
    """What a run has written to one file and not yet saved, shared by every handle that writes the file.

    ``guard`` is the version the body is saved over, :data:`~vfs.vid.ABSENT` for a file the run makes, and ``None``
    where the storage names no version, so the file can only be added to. ``size`` is the stored file's.

    ``data`` is the whole body, once it is held. ``tail`` is what was added at the end and is not saved, while the
    program has done nothing but add; it is ``None`` once the body must be saved whole. ``mixed`` says that another
    caller's change stands among the bytes added, and ``doubted`` that a save was sent and never answered.
    ``shown`` says that the program was given bytes of the stored file, which the body then stays held to.

    ``failed`` is the first refused write, after which nothing is saved.
    ``writers`` are the handles that write the body, ``users`` counts those that read it too, and ``counted`` is
    what the body holds of the run's ``hold_bytes``.
    """

    path: str
    guard: VidOrAbsent | None
    size: int = 0
    mtime_ns: int = 0
    source: str | None = None
    data: bytearray | None = None
    tail: bytearray | None = None
    changed: bool = False
    exclusive: bool = False
    mixed: bool = False
    shown: bool = False
    failed: FailedWrite | None = None
    can_write: bool = True
    doubted: bool = False
    writers: set[int] = field(default_factory=set)
    users: int = 0
    counted: int = 0

    @property
    def stat(self) -> Stat:
        """The file as the program has left it: its size with what is not saved, and the time of the last change."""
        size = self.size + len(self.tail or b"") if self.data is None else len(self.data)
        return Stat("file", size, self.mtime_ns)


@dataclass(slots=True)
class OpenHandle:
    """One open file or folder of a run: what its open saw, and the one window of it held now, empty once dropped.

    ``body`` is the body the handle writes, or reads because the run changed the file it had open. ``sink`` marks
    an open of :data:`NULL_DEVICE` to write.
    """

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
    body: PendingBody | None = None
    sink: bool = False

    def holds(self, offset: int) -> bool:
        """Whether the byte at *offset* is in the window."""
        return self.window_start <= offset < self.window_start + len(self.window)

    @property
    def stat(self) -> Stat:
        """The facts the open saw, which stand for as long as it is open; of a file the run changes, those now."""
        return Stat(self.kind, self.size, self.mtime_ns) if self.body is None else self.body.stat


# ---------------------------------------------------------------------------
# The provider of one run
# ---------------------------------------------------------------------------


class CallerFiles:
    """The files of one caller, for one run of a program, which wasiverse asks by open handle.

    ``router`` is what each verb is called on, the file system or a session's guard, and ``authority`` is
    whom each is called as. ``windows`` is what each window after an open's first is read from, and is
    ``router`` when it is not given. Through a guard a ``read`` leaves its session a stamp of the version
    it answered, and a later window that finds another version is refused to the program, so a session's
    provider is handed the file system itself there.

    ``charge`` is called once before each verb call and never otherwise. An ``Errno`` it returns is the
    file call's answer, and the verb is not called.

    ``hold_bytes`` is the most bytes that files written and not yet saved hold in memory together. A write past
    it answers ``EFBIG``, and the file it was meant for is not saved until the program begins it again.

    ``home`` is the program's ``HOME``, where a file of its settings may be missing in silence (:attr:`evidence`).

    A run is remembered by its open handles, at most :data:`HELD_WINDOWS` windows, the bodies it has not saved,
    and one version for each path it opened. A second open, a second question and a second listing each ask again,
    so a change of rights is met at the next call. Each change stands on its own: a program refused at its third
    file leaves the first two.

    Every refusal is returned as an ``Errno`` and none is raised, so wasiverse records a fault only where
    vfs itself broke. The methods that may call a verb are coroutines. ``close`` is a plain function that returns
    one only where a body is to be saved, since wasiverse closes a cancelled run's handles from code that cannot
    wait.
    """

    def __init__(
        self,
        router: ProgramRouter,
        authority: Authority,
        *,
        charge: Callable[[], Errno | None],
        hold_bytes: int,
        windows: Router | None = None,
        home: str | None = None,
    ) -> None:
        self._router = router
        self._windows: Router | ProgramRouter = router if windows is None else windows
        self._authority = authority
        self._charge = charge
        self._hold_bytes = hold_bytes
        self._home = None if home is None else normalize_path(home)
        self._refused_reads = RefusalLog()
        self._refused_changes = RefusalLog()
        self._numbers = count(1)
        self._handles: dict[int, OpenHandle] = {}
        # The handles that hold a window, the one used least recently first.
        self._holding: dict[int, None] = {}
        # Every path below is spelled as ``normalize_path`` gives it.
        self._bodies: dict[str, PendingBody] = {}
        # The version the run last saw of each file it read or changed.
        self._seen: dict[str, VidOrAbsent] = {}
        # The files the run made, and the folders it was told it may make files in.
        self._made: set[str] = set()
        self._folders: set[str] = set()
        # The bytes all bodies hold, those of a body no path leads to any more among them.
        self._held_bytes = 0

    @property
    def evidence(self) -> list[ResultError]:
        """The refusals worth telling the caller, each once and as a warning, as a shell line keeps its own.

        First every change that was refused, and every file that was not saved because a write to it was. For a
        program that exits 0 after a refused close this is the only sign of it, so no number of refused reads
        hides one. Then each refused ``read`` or ``ls``, and each file that changed while it was open. A ``stat``
        that found nothing is not kept, since a program asks after many paths that need not be there. Nor is a
        ``read`` or ``ls`` that found nothing in one of :data:`HOST_FOLDERS`, or at a name that begins with a dot
        in the run's ``home``, where a program keeps its settings: ``sqlite3`` asks for both at every start. A dot
        name in any other folder is kept, since a file closed to the caller is told as one that is not there.
        """
        return [*self._refused_changes.evidence, *self._refused_reads.evidence]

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
        """A handle on the file or folder at *path*: one ``read`` of the first window, or one ``stat``.

        A program that opens a folder without saying so learns that it is one from the ``read``'s refusal,
        and from one ``stat`` more where the refusal does not say.

        An open that creates, truncates, appends, or asks for any access but ``ro`` is an open to write. It writes
        nothing yet, and it refuses whatever one ``stat`` can tell: a directory, a file the caller may not
        overwrite, or one that changed since the run last saw it. A file that is not there also needs a ``stat``
        of its folder, once a folder.
        """
        key = normalize_path(path)
        if not (create or exclusive or truncate or append) and access == "ro":
            return await self._open_to_read(path, key, folder_only=folder_only)
        if key == NULL_DEVICE:
            taken = create and exclusive
            return Errno.EEXIST if taken else self._handed(OpenHandle(key, "file", sink=True))
        body = self._bodies.get(key)
        if body is None:
            adds = append and not truncate and not exclusive
            found = await self._found(key, create=create, exclusive=exclusive, adds=adds)
            if isinstance(found, Errno):
                return found
            body = self._bodies[key] = found
        elif create and exclusive:
            return Errno.EEXIST
        elif truncate and not body.can_write:
            return Errno.EACCES
        elif truncate and (refusal := self._unreplaceable(body)) is not None:
            return refusal.errno
        if truncate:
            self._cut(body)
        handle, stat = self._handed(OpenHandle(key, "file", body=body))
        body.writers.add(handle)
        return handle, stat

    async def read_at(self, handle: int, offset: int, max_bytes: int) -> bytes | Errno:
        """At most *max_bytes* from *offset*, to the end of the window that holds it, fetched if it is not held.

        A program asks again after a short answer. An empty one says the file ends, so it is given at or past
        the end alone. A file the run has changed is read back from memory, with what is not saved.
        """
        opened = self._handles.get(handle)
        if opened is None:
            return Errno.EBADF
        if opened.kind == "dir":
            return Errno.EISDIR
        if opened.body is not None:
            return await self._read_body(handle, opened, opened.body, offset, max_bytes)
        if offset >= opened.size:
            return b""
        if not opened.holds(offset) and (refusal := await self._fetch(opened, offset)) is not None:
            return refusal
        return self._from_window(handle, opened, offset, max_bytes)

    async def write(self, handle: int, data: bytes, *, offset: int | None = None, append: bool = False) -> int | Errno:
        """The count of *data*, all of it, taken into the file's body in memory; the store is not asked to change.

        A write in the middle of a stored file first fetches the whole of it, since it is saved whole. A write that
        is refused leaves the body as it was and stops the file from being saved.
        """
        opened, body = self._written_by(handle)
        if opened is None:
            return Errno.EBADF
        if body is None:
            return len(data)
        if body.failed is not None:
            return body.failed.errno
        if not data:
            return 0
        if append and body.tail is not None:
            if self._over(len(data) * (1 if body.data is None else 2)):
                return self._fail(body, self._too_much(body))
            body.tail += data
            if body.data is not None:
                body.data += data
            self._changed(body)
            return len(data)
        whole = await self._made_whole(body, opened)
        if isinstance(whole, FailedWrite):
            return self._fail(body, whole)
        start = len(whole) if append or offset is None else offset
        if self._over(max(0, start + len(data) - len(whole)) - len(body.tail or b"")):
            return self._fail(body, self._too_much(body))
        whole += bytes(max(0, start - len(whole)))
        whole[start : start + len(data)] = data
        body.tail = None
        self._changed(body)
        return len(data)

    async def set_size(self, handle: int, size: int) -> Errno | None:
        """Cut the file's body to *size*, or lengthen it with zeros, in memory alone.

        A cut to 0 begins the body again, so a file that a refused write had stopped from being saved is saved.
        """
        opened, body = self._written_by(handle)
        if opened is None:
            return Errno.EBADF
        if body is None:
            return None
        if size == 0:
            if self._at_its_path(body) and (refusal := self._unreplaceable(body)) is not None:
                return self._fail(body, refusal)
            self._cut(body)
            return None
        if body.failed is not None:
            return body.failed.errno
        whole = await self._made_whole(body, opened)
        if isinstance(whole, FailedWrite):
            return self._fail(body, whole)
        if self._over(max(0, size - len(whole)) - len(body.tail or b"")):
            return self._fail(body, self._too_much(body))
        del whole[size:]
        whole += bytes(size - len(whole))
        body.tail = None
        self._changed(body)
        return None

    def stat_handle(self, handle: int) -> Stat | Errno:
        """The facts the open saw, or those of the body the run has changed, with no verb."""
        opened = self._handles.get(handle)
        return Errno.EBADF if opened is None else opened.stat

    def set_flags(self, handle: int, *, append: bool = False, nonblock: bool = False) -> Errno | None:
        """Nothing: each write says itself whether it adds to the end."""
        return None if handle in self._handles else Errno.EBADF

    async def sync(self, handle: int, *, data_only: bool = False) -> Errno | None:
        """Save what the run has written to the file, by one ``write``; nothing for a file open to read.

        A refused save leaves the body and the version it is held to as they were, so the close is refused too.
        """
        opened = self._handles.get(handle)
        if opened is None:
            return Errno.EBADF
        return await self._saved(opened.body) if opened.body is not None and handle in opened.body.writers else None

    def close(self, handle: int, *, commit: bool = True) -> Awaitable[Errno | None] | Errno | None:
        """Forget the handle, and where *commit* is true and something is not saved, the coroutine that saves it.

        *commit* is false for a file still open when a run is stopped, which is left as it was. The handle is gone
        when this returns, whether or not the save is then awaited, and the body once the save ends in any way.
        """
        self._holding.pop(handle, None)
        opened = self._handles.pop(handle, None)
        if opened is None:
            return Errno.EBADF
        body = opened.body
        if body is None:
            return None
        if commit and handle in body.writers and (body.changed or body.failed is not None):
            return self._last_saved(body, handle)
        self._let_go(body, handle)
        return None

    # -------------------------------------------------------------------
    # Paths and folders
    # -------------------------------------------------------------------

    async def stat_path(self, path: str, *, follow_symlinks: bool = True) -> Stat | Errno:
        """One ``stat`` of *path*, or the body the run has open to write there, which no verb is asked for.

        vfs keeps no links, so following them changes nothing.
        """
        if (body := self._bodies.get(normalize_path(path))) is not None:
            return body.stat
        row = await self._stat(path)
        if isinstance(row, Errno):
            return row
        return Stat(_kind_of(row), row.size_bytes or 0, mtime_ns(row.updated_at))

    async def readdir_page(
        self, handle: int, cursor: str | None = None, max_entries: int = 256
    ) -> tuple[list[tuple[str, str]], str | None] | Errno:
        """One page of a folder's names and kinds, by one ``ls``, and the cursor of the next page.

        A listing that a budget cut short is ``EIO``, since a program sees no warning and would take it as
        whole. ``/trash``, and the trash of a mount beneath it, lists what was deleted at every depth, and is
        given as a tree, each name once: the names a later row may lie beneath travel in the cursor. A page left
        with no name is passed over while more follow, because wasiverse ends a listing there.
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
            if is_face_trash_path(folder):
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
    # Changes of names
    # -------------------------------------------------------------------

    async def mkdir(self, path: str) -> Errno | None:
        """One ``mkdir`` of *path* alone: ``EEXIST`` where a name is taken, ``ENOENT`` where its folder is missing."""
        if (spent := self._charge()) is not None:
            return spent
        made = await self._router.mkdir(path, parents=False, exist_ok=False, authority=self._authority)
        return self._refused_change(made.failures[0], path) if made.failures else None

    async def remove(self, path: str) -> Errno | None:
        """Delete the file at *path*, at the version the run last saw, by one ``stat`` and one ``delete``.

        A handle that has changed the file goes on in memory, and what it writes is not saved; one that has not can
        read no more than the window it holds. A file the run made and never saved is forgotten with no verb.
        """
        key = normalize_path(path)
        body = self._bodies.get(key)
        if body is not None and body.guard == ABSENT and not body.mixed and not body.doubted:
            del self._bodies[key]
            return None
        row = await self._stat(key, KIND_COLUMNS)
        if isinstance(row, Errno):
            return row
        if row.kind == "directory":
            return Errno.EISDIR
        vid = self._seen.get(key, row.vid)
        if vid == ABSENT:
            return Errno.ESTALE
        refusal = await self._deleted(key, vid)
        if refusal is None:
            self._seen[key] = ABSENT
            self._made.discard(key)
            self._bodies.pop(key, None)
        return refusal

    async def rmdir(self, path: str) -> Errno | None:
        """Delete the empty folder at *path*, by one ``stat`` and one ``delete``; ``ENOTDIR`` for a file."""
        key = normalize_path(path)
        row = await self._stat(key, KIND_COLUMNS)
        if isinstance(row, Errno):
            return row
        if row.kind != "directory":
            return Errno.ENOTDIR
        refusal = await self._deleted(key, None)
        if refusal is None:
            self._folders = {folder for folder in self._folders if not _within(folder, key)}
        return refusal

    async def rename(self, old_path: str, new_path: str) -> Errno | None:
        """Move *old_path* to *new_path*, over a file that is there, each held to the version the run last saw.

        A program that saves a file by writing a temporary one and renaming it over the first keeps the first: a
        file the run made is copied over it and deleted, so the file keeps its history, its owner and its
        executable bit. Any other file is moved, and the one it replaces goes to the trash. What is written to the
        file and not saved is saved first, and handles that write it follow it to its new name; one open to read
        keeps the window it holds and answers ``ESTALE`` past it.
        """
        old, new = normalize_path(old_path), normalize_path(new_path)
        if old == new:
            found = await self.stat_path(old)
            return found if isinstance(found, Errno) else None
        if (body := self._bodies.get(old)) is not None and (refusal := await self._saved(body)) is not None:
            return refusal
        held = {old: self._seen.get(old), new: self._seen.get(new)}
        there, made = held[new], old in self._made
        if made and there is not None and there != ABSENT:
            return await self._copied_over(old, new, held)
        if (spent := self._charge()) is not None:
            return spent
        replace = not made and there != ABSENT
        moved = await self._router.move(
            old,
            new,
            replace=replace,
            if_vid=held[old],
            if_dest_vid=there if replace else None,
            authority=self._authority,
        )
        if not moved.failures:
            self._follow(old, new, moved.rows[0])
            return None
        fact = moved.failures[0]
        if made and there is None and kind_family(fact.kind) is ErrorKind.exists:
            return await self._copied_over(old, new, held)
        return self._refused_change(fact, new, held, taken=Errno.ESTALE if there == ABSENT else Errno.EEXIST)

    async def set_times(self, request: Mapping[str, Any]) -> Errno | None:
        """Nothing is changed: vfs keeps its own times. Of a path, one ``stat`` says whether it is there.

        It succeeds because ``cp -p`` and ``shutil.copy2`` set times after a copy that has landed.
        """
        if request["path"] is None:
            return None
        found = await self.stat_path(f"/{request['path']}")
        return found if isinstance(found, Errno) else None

    # -------------------------------------------------------------------
    # Opening
    # -------------------------------------------------------------------

    async def _open_to_read(self, path: str, key: str, *, folder_only: bool) -> tuple[int, Stat] | Errno:
        """A handle to read what the run has changed of the file, or else what is stored, which the run then saw."""
        body = self._bodies.get(key)
        if body is not None and body.changed:
            return Errno.ENOTDIR if folder_only else self._handed(OpenHandle(key, "file", body=body))
        if folder_only:
            return await self._open_folder(path)
        if (spent := self._charge()) is not None:
            return spent
        result = await self._router.read(path, columns=READ_COLUMNS, range=(0, WINDOW_BYTES), authority=self._authority)
        if result.failures:
            fact = result.failures[0]
            if kind_family(fact.kind) is ErrorKind.not_found:
                self._seen[key] = ABSENT
            return await self._open_refused(path, fact)
        opened = _opened_file(path, result.rows[0])
        if opened is None:
            return Errno.EIO
        self._saw(key, opened.vid)
        return self._handed(opened)

    async def _found(self, key: str, *, create: bool, exclusive: bool, adds: bool) -> PendingBody | Errno:
        """The body of an open to write of *key*, nothing changed in it, or what one ``stat`` can refuse now.

        An open that only *adds* is asked for less: a caller may add to a file it may not replace, and an append
        is lawful whatever the run saw of the file before.
        """
        row = await self._stat(key, WRITE_STAT_COLUMNS)
        tail = bytearray() if adds else None
        if row is Errno.ENOENT and create:
            if (refusal := await self._takes_a_name(key)) is not None:
                return refusal
            now = mtime_ns(datetime.now(UTC))
            body = PendingBody(
                key, ABSENT, mtime_ns=now, data=bytearray(), tail=tail, changed=True, exclusive=exclusive
            )
            return Errno.ESTALE if not adds and self._moved_on(body) else body
        if isinstance(row, Errno):
            return row
        if row.kind == "directory":
            return Errno.EISDIR
        if create and exclusive:
            return Errno.EEXIST
        body = PendingBody(
            path=key,
            guard=row.vid,
            size=row.size_bytes or 0,
            mtime_ns=mtime_ns(row.updated_at),
            source=row.source,
            tail=tail,
            can_write=row.can_write is True,
        )
        if adds:
            return body
        if not body.can_write:
            return Errno.EACCES
        refusal = self._unreplaceable(body)
        return body if refusal is None else refusal.errno

    async def _takes_a_name(self, key: str) -> Errno | None:
        """Why a new file cannot be made in the folder of *key*, asked by one ``stat`` until the folder passes."""
        folder = key.rpartition("/")[0] or "/"
        if folder in self._folders:
            return None
        row = await self._stat(folder, WRITE_STAT_COLUMNS)
        if isinstance(row, Errno):
            return row
        if row.kind != "directory":
            return Errno.ENOTDIR
        if row.can_write is not True:
            return Errno.EACCES
        self._folders.add(folder)
        return None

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

    async def _stat(self, path: str, columns: frozenset[str] = STAT_COLUMNS) -> EntryRow | Errno:
        """The row of one charged ``stat``, or the errno of its refusal, kept unless it is a plain miss."""
        if (spent := self._charge()) is not None:
            return spent
        result = await self._router.stat(path, columns=columns, authority=self._authority)
        if not result.failures:
            return result.rows[0]
        fact = result.failures[0]
        return errno_of(fact, path) if is_stat_miss(fact.kind) else self._refused(fact, path)

    async def _fetch(self, opened: OpenHandle, offset: int) -> Errno | None:
        """Replace the window with the one that holds *offset*, of the version the open saw, or say why not."""
        row = await self._window_row(self._windows, opened.path, opened.source, offset)
        if isinstance(row, FailedWrite):
            return self._refused_read(row)
        if not _is_the_opened(opened, row):
            return self._refused_read(_stale(opened.path))
        window = _window_of(row)
        if not window.holds(offset):
            return Errno.EIO
        opened.window, opened.window_start = window.body, window.start
        return None

    async def _window_row(
        self, router: Router | ProgramRouter, path: str, source: str | None, offset: int
    ) -> EntryRow | FailedWrite:
        """The row of one charged ``read`` of the window that holds *offset*, asked of *router*, or its refusal.

        A window starts at a multiple of its size, so a file read backward is not fetched again at each step. A
        file that has gone from the path, or from the caller's sight, is one that changed.
        """
        if (spent := self._charge()) is not None:
            return FailedWrite(spent, None)
        columns = DATA_COLUMNS if source == "bytes" else READ_COLUMNS
        asked = (offset - offset % WINDOW_BYTES, WINDOW_BYTES)
        result = await router.read(path, columns=columns, range=asked, authority=self._authority)
        if not result.failures:
            return result.rows[0]
        fact = result.failures[0]
        if kind_family(fact.kind) in (ErrorKind.not_found, ErrorKind.wrong_kind):
            return _stale(path)
        return FailedWrite(errno_of(fact, path), fact)

    def _refused_read(self, refusal: FailedWrite) -> Errno:
        """The errno of a refused window, whose fact is kept as evidence."""
        if refusal.fact is not None:
            self._refused_reads.keep(refusal.fact)
        return refusal.errno

    def _refused(self, fact: ResultError, path: str) -> Errno:
        """The errno of a refused ``read``, ``ls`` or ``stat``, kept as evidence unless programs ask it at a start."""
        if not _is_a_start_miss(fact, path, self._home):
            self._refused_reads.keep(fact)
        return errno_of(fact, path)

    def _handed(self, opened: OpenHandle) -> tuple[int, Stat]:
        """*opened* under a number no handle of this run has had, with its facts."""
        handle = next(self._numbers)
        self._handles[handle] = opened
        if opened.body is not None:
            opened.body.users += 1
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

    def _from_window(self, handle: int, opened: OpenHandle, offset: int, max_bytes: int) -> bytes:
        """What the window of *handle*, which holds *offset*, has from there."""
        self._hold(handle)
        start = offset - opened.window_start
        return opened.window[start : start + max_bytes]

    # -------------------------------------------------------------------
    # Pending bodies
    # -------------------------------------------------------------------

    def _written_by(self, handle: int) -> tuple[OpenHandle | None, PendingBody | None]:
        """The open file *handle* writes and its body, no body for the null device, and neither for another handle."""
        opened = self._handles.get(handle)
        if opened is not None and opened.sink:
            return opened, None
        if opened is None or opened.body is None or handle not in opened.body.writers:
            return None, None
        return opened, opened.body

    async def _read_body(
        self, handle: int, opened: OpenHandle, body: PendingBody, offset: int, max_bytes: int
    ) -> bytes | Errno:
        """What a handle on *body* reads: the body where it is held whole or must be, and else one window."""
        if body.data is None:
            if body.guard is None:
                return Errno.ENOTSUP
            if body.tail and (refusal := await self._gathered(body, opened, shown=True)) is not None:
                return self._refused_read(refusal)
        if body.data is not None:
            return bytes(body.data[offset : offset + max_bytes])
        if offset < body.size and not opened.holds(offset):
            window = await self._shown_window(body, offset)
            if isinstance(window, FailedWrite):
                return self._refused_read(window)
            if offset < body.size and not window.holds(offset):
                return Errno.EIO
            opened.window, opened.window_start = window.body, window.start
        return b"" if offset >= body.size else self._from_window(handle, opened, offset, max_bytes)

    async def _shown_window(self, body: PendingBody, offset: int) -> _Window | FailedWrite:
        """The window that holds *offset*, for the program to read.

        The first one a program is shown is the router's own ``read``, so a session is stamped with it, and the
        body and the run's record are held to the version it answers from then on. A body whose save was never
        answered is not moved so, since what it added may already be there.
        """
        if body.shown or body.doubted or not self._at_its_path(body):
            return _stale(body.path) if body.mixed else await self._guarded_window(body, offset)
        row = await self._window_row(self._router, body.path, body.source, offset)
        if isinstance(row, FailedWrite):
            return row
        asked, body.source = body.source, row.source
        body.guard, body.size, body.mixed, body.shown = row.vid, row.size_bytes or 0, False, True
        self._saw(body.path, row.vid)
        misread = (asked == "bytes") != (row.source == "bytes")
        return await self._guarded_window(body, offset) if misread else _window_of(row)

    async def _guarded_window(self, body: PendingBody, offset: int) -> _Window | FailedWrite:
        """The window that holds *offset*, asked past a session's guard, of the version *body* is held to."""
        while True:
            row = await self._window_row(self._windows, body.path, body.source, offset)
            if isinstance(row, FailedWrite):
                return row
            if row.vid != body.guard:
                return _stale(body.path)
            asked, body.source = body.source, row.source
            if (asked == "bytes") == (row.source == "bytes"):
                return _window_of(row)

    async def _gathered(self, body: PendingBody, opened: OpenHandle, *, shown: bool) -> FailedWrite | None:
        """Hold the whole stored body with what was added after it, or say why not and hold nothing more.

        It begins with the window *opened* holds. Where the bytes are *shown* to the program, the first window is
        a read like any other. Where they are fetched for a change alone, the run has still not seen them.
        """
        whole, held = bytearray(), _Window(opened.window_start, opened.window)
        fetch = self._shown_window if shown else self._guarded_window
        first, tail = shown and not body.shown, len(body.tail or b"")
        while first or len(whole) < body.size:
            window = held
            if first or not held.holds(len(whole)):
                if self._over(body.size + tail):
                    return self._too_much(body)
                fetched = await fetch(body, len(whole))
                if isinstance(fetched, FailedWrite):
                    return fetched
                window, first = fetched, False
                if len(whole) < body.size and not window.holds(len(whole)):
                    return FailedWrite(Errno.EIO, classified(ErrorKind.unavailable, Path(body.path)))
            whole += window.body[len(whole) - window.start :]
        if self._over(body.size + tail):
            return self._too_much(body)
        body.data = whole + (body.tail or b"")
        self._recount(body)
        return None

    async def _made_whole(self, body: PendingBody, opened: OpenHandle) -> bytearray | FailedWrite:
        """The whole of *body*, to be changed anywhere in it, or why it may not be replaced or cannot be fetched."""
        appends = body.tail is not None and self._at_its_path(body)
        if appends and (refusal := self._unreplaceable(body)) is not None:
            return refusal
        if body.data is None and (refusal := await self._gathered(body, opened, shown=False)) is not None:
            return refusal
        assert body.data is not None
        return body.data

    def _unreplaceable(self, body: PendingBody) -> FailedWrite | None:
        """Why *body* may not be saved whole: nothing names the version it would replace, or the run saw another."""
        if body.guard is None:
            detail = "its storage names no version for a change to be held to"
            return FailedWrite(Errno.ENOTSUP, classified(ErrorKind.unsupported, Path(body.path), detail=detail))
        return _stale(body.path) if self._moved_on(body) else None

    def _moved_on(self, body: PendingBody) -> bool:
        """Whether saving *body* whole would replace a change the run did not see."""
        return body.mixed or self._seen.get(body.path, body.guard) != body.guard

    def _at_its_path(self, body: PendingBody) -> bool:
        """Whether *body* is what its path is saved from: the run did not remove it, and a handle still writes it."""
        return self._bodies.get(body.path) is body

    def _cut(self, body: PendingBody) -> None:
        """Begin *body* again with nothing in it, whatever was refused before."""
        body.data, body.tail, body.failed = bytearray(), None, None
        self._changed(body)

    def _changed(self, body: PendingBody) -> None:
        """Mark a change of *body*, which every handle of the version it is held to reads from now on.

        A reader of another version keeps its own, since one handle must never give bytes of two.
        """
        if not body.changed:
            body.changed = True
            for handle, opened in self._handles.items():
                if opened.body is None and opened.vid is not None and opened.vid == body.guard:
                    opened.body, body.shown = body, True
                    body.users += 1
                if opened.body is body:
                    opened.window = b""
                    self._holding.pop(handle, None)
        body.mtime_ns = mtime_ns(datetime.now(UTC))
        self._recount(body)

    def _over(self, more: int) -> bool:
        """Whether *more* bytes would take the bodies past what they may hold together."""
        return self._held_bytes + more > self._hold_bytes

    def _recount(self, body: PendingBody) -> None:
        """Count what *body* holds now, and nothing once no handle is open on it."""
        now = len(body.data or b"") + len(body.tail or b"") if body.users else 0
        self._held_bytes += now - body.counted
        body.counted = now

    def _too_much(self, body: PendingBody) -> FailedWrite:
        """The refusal of a write past ``hold_bytes``."""
        detail = f"the files a program has written and not saved may hold {self._hold_bytes} bytes together"
        data = {"budget": "hold_bytes", "limit": self._hold_bytes}
        fact = classified(ErrorKind.budget_exhausted, Path(body.path), detail=detail, data=data)
        return FailedWrite(Errno.EFBIG, fact)

    def _fail(self, body: PendingBody, refusal: FailedWrite) -> Errno:
        """The errno of a refused write to *body*, which is not saved from now on; the first refusal is kept."""
        if body.failed is None:
            fact = refusal.fact
            if refusal.errno is Errno.ESTALE:
                fact = changed_since_read(Path(body.path))
            if fact is not None:
                message = f"the file was not saved, because a write to it was refused: {fact.message}"
                fact = fact.model_copy(update={"message": message})
            body.failed = FailedWrite(refusal.errno, fact)
        return refusal.errno

    def _let_go(self, body: PendingBody, handle: int) -> None:
        """Take a closed *handle* off *body*, which leaves its path with the last handle that writes it."""
        body.writers.discard(handle)
        body.users -= 1
        if not body.writers and self._at_its_path(body):
            del self._bodies[body.path]
        self._recount(body)

    # -------------------------------------------------------------------
    # Saving
    # -------------------------------------------------------------------

    async def _last_saved(self, body: PendingBody, handle: int) -> Errno | None:
        """Save *body* for a handle that is closed, and let the handle go even where the save raises."""
        try:
            return await self._saved(body)
        finally:
            self._let_go(body, handle)

    async def _saved(self, body: PendingBody) -> Errno | None:
        """Send what is not saved of *body* by one ``write``, or say why it is not saved."""
        if not self._at_its_path(body):
            return None
        if body.failed is not None:
            if body.failed.fact is not None:
                self._refused_changes.keep(body.failed.fact)
            return body.failed.errno
        if not body.changed:
            return None
        return await (self._saved_whole(body) if body.tail is None else self._saved_added(body, body.tail))

    async def _saved_whole(self, body: PendingBody) -> Errno | None:
        """Replace the file with *body*, at the version it is held to, or make it where none is there."""
        assert body.data is not None
        if (spent := self._charge()) is not None:
            return spent
        answer = await self._router.write(
            path=body.path, **_as_written(body.data), if_vid=body.guard, authority=self._authority
        )
        if answer.failures:
            fact = answer.failures[0]
            body.doubted = body.doubted or kind_family(fact.kind) is ErrorKind.in_doubt
            taken = Errno.EEXIST if body.exclusive else Errno.ESTALE
            return self._refused_change(fact, body.path, {body.path: body.guard}, taken=taken)
        row = answer.rows[0]
        self._keep_made(row, body.path)
        self._saw(body.path, row.vid)
        body.guard, body.size = row.vid, len(body.data)
        body.changed = body.doubted = False
        return None

    async def _saved_added(self, body: PendingBody, tail: bytearray) -> Errno | None:
        """Add *tail* to the file: under the version *body* is held to, and with none if another change came between.

        Only the storage can say whether one did. Where none did, the run still knows all that the file holds, and
        what it saw of it moves to the version it made.
        """
        held = None if body.mixed or body.guard == ABSENT else body.guard
        if (spent := self._charge()) is not None:
            return spent
        answer = await self._router.write(
            path=body.path, **_as_written(tail), append=True, if_vid=held, authority=self._authority
        )
        if held is not None and answer.failures and not body.doubted and _outdated(answer.failures[0], body.path):
            body.mixed, held = True, None
            if (spent := self._charge()) is not None:
                return spent
            answer = await self._router.write(
                path=body.path, **_as_written(tail), append=True, authority=self._authority
            )
        if answer.failures:
            return self._refused_append(answer.failures[0], body, held)
        row = answer.rows[0]
        self._keep_made(row, body.path)
        if held is not None:
            if self._seen.get(body.path) == held:
                self._saw(body.path, row.vid)
            body.guard = row.vid
        elif body.guard == ABSENT and not body.mixed and row.status == "created":
            self._saw(body.path, row.vid)
            body.guard = row.vid
        else:
            body.mixed, body.data = True, None
        body.tail, body.size, body.source = bytearray(), row.size_bytes or 0, None
        body.changed = body.doubted = False
        self._recount(body)
        return None

    def _refused_append(self, fact: ResultError, body: PendingBody, held: Vid | None) -> Errno:
        """The errno of an append that did not land, or that may have.

        One sent under a version is safe to send again, since it lands only once under it. One sent with none is
        not, so where its answer never came the body is not sent again.
        """
        errno = self._refused_change(fact, body.path, {body.path: held})
        if kind_family(fact.kind) is ErrorKind.in_doubt:
            body.doubted = True
            if held is None:
                body.failed = FailedWrite(errno, fact)
        return errno

    # -------------------------------------------------------------------
    # What the run last saw
    # -------------------------------------------------------------------

    def _saw(self, path: str, vid: Vid | None) -> None:
        """Hold the run's next change of *path* to *vid*, or to nothing where the storage names no version."""
        if vid is None:
            self._seen.pop(path, None)
        else:
            self._seen[path] = vid

    def _keep_made(self, row: Change, path: str) -> None:
        """Remember that the run made the file at *path*, where *row* says so."""
        if row.status == "created":
            self._made.add(path)

    def _refused_change(
        self,
        fact: ResultError,
        path: str,
        held: Mapping[str, VidOrAbsent | None] = MappingProxyType({}),
        *,
        taken: Errno = Errno.EEXIST,
    ) -> Errno:
        """The errno of a change that was refused, which is kept as evidence.

        *held* names what the change was sent to require at each path: a file that is no longer where the run saw
        it has changed, and a path that never held one is missing. *taken* answers a name that is in use.
        """
        self._refused_changes.keep(fact)
        family = kind_family(fact.kind)
        if family is ErrorKind.exists:
            return taken
        if family is ErrorKind.not_found and held.get(str(fact.path)) not in (None, ABSENT):
            return Errno.ESTALE
        return errno_of(fact, path)

    async def _deleted(self, key: str, vid: Vid | None) -> Errno | None:
        """One ``delete`` of a file, or of a folder that is empty."""
        if (spent := self._charge()) is not None:
            return spent
        answer = await self._router.delete(key, cascade=False, if_vid=vid, authority=self._authority)
        return self._refused_change(answer.failures[0], key, {key: vid}) if answer.failures else None

    async def _copied_over(self, old: str, new: str, held: Mapping[str, VidOrAbsent | None]) -> Errno | None:
        """Put the body of *old*, which the run made, in the file at *new*, and delete *old*.

        The rename has done what the program asked once the copy lands, so a ``delete`` that is refused is kept as
        evidence and the file it left stays known.
        """
        if (spent := self._charge()) is not None:
            return spent
        copied = await self._router.copy(
            old, new, replace=True, if_vid=held[old], if_dest_vid=held[new], authority=self._authority
        )
        if copied.failures:
            return self._refused_change(copied.failures[0], new, held)
        row = copied.rows[0]
        self._made.discard(old)
        self._keep_made(row, new)
        self._saw(new, row.vid)
        self._take_body(old, new, row)
        if await self._deleted(old, held[old]) is None:
            self._seen[old] = ABSENT
        return None

    def _follow(self, old: str, new: str, row: Change) -> None:
        """Take what the run knows of *old*, and of all beneath a folder, to *new*, in place of what it knew there."""
        if row.kind != "directory":
            made = old in self._made
            self._made -= {old, new}
            self._made |= {new} if made else set()
            self._seen[old] = ABSENT
            self._saw(new, row.vid)
            self._take_body(old, new, row)
            return
        self._seen = _carried(self._seen, old, new)
        self._made = set(_carried(dict.fromkeys(self._made), old, new))
        self._folders = {path for path in self._folders if not _within(path, old) and not _within(path, new)}
        self._bodies = _carried(self._bodies, old, new)
        for path, body in self._bodies.items():
            body.path = path

    def _take_body(self, old: str, new: str, row: Change) -> None:
        """Move the pending body of a file renamed to *new*, over any body there, which is then saved nowhere."""
        self._bodies.pop(new, None)
        body = self._bodies.pop(old, None)
        if body is not None:
            body.path, body.guard = new, row.vid
            self._bodies[new] = body


def caller_mount(files: CallerFiles) -> wasiverse.Mount:
    """The one mount of a run: *files* at ``/``, writable, so a program's path is the caller's."""
    return wasiverse.Mount(files, "/", writable=True)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


class _Window(NamedTuple):
    """Some bytes of a file, and where in it they start."""

    start: int
    body: bytes

    def holds(self, offset: int) -> bool:
        """Whether the byte at *offset* is among them."""
        return self.start <= offset < self.start + len(self.body)


def _window_of(row: EntryRow) -> _Window:
    """The bytes *row* carries, none where it carries no body."""
    return _Window(row.range_start or 0, _body_of(row) or b"")


def _stale(path: str) -> FailedWrite:
    """The refusal of a read of a file that is not the one its open saw."""
    fact = classified(ErrorKind.conflict, Path(path), detail="the file changed while it was open")
    return FailedWrite(Errno.ESTALE, fact)


def _outdated(fact: ResultError, path: str) -> bool:
    """Whether *fact* says the file at *path* is not at the version a change was held to, or has gone."""
    family = kind_family(fact.kind)
    return family in _CAME_BETWEEN or (family is ErrorKind.not_found and str(fact.path) == path)


def _as_written(body: bytearray) -> dict[str, Any]:
    """*body* as ``write`` takes it: text where it is UTF-8 with no NUL, so a text file stays one, and else bytes."""
    if b"\0" not in body:
        with contextlib.suppress(UnicodeDecodeError):
            return {"content": body.decode()}
    return {"data": bytes(body)}


def _within(path: str, folder: str) -> bool:
    """Whether *path* is *folder* or lies beneath it."""
    return path == folder or path.startswith(f"{folder}/")


def _carried(known: Mapping[str, _V], old: str, new: str) -> dict[str, _V]:
    """*known* by path after a folder was renamed: what lay beneath *new* dropped, and what lay beneath *old* there."""
    kept = {path: value for path, value in known.items() if not _within(path, new)}
    return {new + path.removeprefix(old) if _within(path, old) else path: value for path, value in kept.items()}


def _names_a_directory(fact: ResultError) -> bool:
    """Whether *fact* refuses a verb because a directory is at the path, and says so."""
    return kind_family(fact.kind) is ErrorKind.wrong_kind and (fact.data or {}).get("kind") == "directory"


def _is_a_start_miss(fact: ResultError, path: str, home: str | None) -> bool:
    """Whether *fact* says that the caller sees nothing at *path*, a file of a host's or a program's own in *home*."""
    if kind_family(fact.kind) not in (ErrorKind.not_found, ErrorKind.unauthenticated):
        return False
    key = normalize_path(path)
    folder, _, name = key.rpartition("/")
    is_a_setting = name.startswith(".") and (folder or "/") == home
    return is_a_setting or any(_within(key, host) for host in HOST_FOLDERS)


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


def _is_the_opened(opened: OpenHandle, row: EntryRow) -> bool:
    """Whether *row* is of the body *opened* saw, told by its size and time where a storage names no version or hash."""
    same = (row.version, row.content_hash) == (opened.version, opened.content_hash)
    if not same or row.version is not None or row.content_hash is not None:
        return same
    size = opened.size if row.size_bytes is None else row.size_bytes
    return (size, mtime_ns(row.updated_at)) == (opened.size, opened.mtime_ns)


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
