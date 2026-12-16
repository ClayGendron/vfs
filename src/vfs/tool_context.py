"""Per-call execution contexts handed to host tools: :class:`ToolContext` and :class:`AsyncToolContext`.

A registered :term:`tool` that needs to read, search, or modify files declares
one parameter annotated as :class:`ToolContext` (for a plain ``def`` function)
or :class:`AsyncToolContext` (for an ``async def`` function). The parameter is
omitted from the tool's schema, manual, and options. For each call, VFS hands
the function a fresh :term:`context` carrying the 29 verbs of the file system
as the caller of that call, with relative paths joined to ``ctx.cwd``.

Every nested call made through a context is a verb call of its own: it passes
the path and parameter gate, is judged by matching policies, leaves a call-log
row whose parent is the enclosing ``exec``, and when called through a
:term:`session` is filed under that session and turn without passing the
session's write guard or touching its stored shell.

When the enclosing call returns, raises, passes its deadline, or is cancelled,
the context ends: every nested call in flight through it is cancelled, and any
further verb call answers ``vfs.cancelled`` without touching storage, policies,
or the call log.
"""

from __future__ import annotations

import contextvars
import threading
from collections.abc import Callable, Coroutine, Iterable, Mapping, Sequence
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Literal, NoReturn, Protocol, TypeVar, overload

from vfs.models import Change, Edge, EdgeChange, Entry, EntryRow, GrepHit
from vfs.ops import TRAVERSE_DEPTH_DEFAULT, TRAVERSE_LIMIT_DEFAULT, TwoPathOperation
from vfs.paths import Path, absolute_from_cwd, resolve_path
from vfs.results import (
    ErrorKind,
    Grants,
    Graph,
    Outcome,
    Ranking,
    Rows,
    Run,
    Versions,
    as_answer,
    classified,
    refused,
)
from vfs.results.execution import run_of

if TYPE_CHECKING:
    import asyncio

    from vfs.authority import Authority
    from vfs.call_ids import SessionLabel
    from vfs.ops import AuthoredProvenance, ByteRange, CaseMode, GrepOutputMode
    from vfs.paths import ObjectKind
    from vfs.storage.grants import GrantLevel, Posture
    from vfs.storage.replace import EditOperation
    from vfs.vid import Vid

A = TypeVar("A", bound=Outcome)

_UNPICKLABLE_DETAIL: Final = "a tool context cannot be pickled; it belongs to one running call"
_LOOP_THREAD_DETAIL: Final = "called on the kernel's loop thread; an async tool declares AsyncToolContext"
_ENDED_DETAIL: Final = "the tool's call has ended; a change in flight may have landed"


# ---------------------------------------------------------------------------
# Public tool contexts and call lifecycle
# ---------------------------------------------------------------------------


class _VerbHost(Protocol):
    """Structural protocol for the kernel verb methods forwarded by a tool context."""

    async def read(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
        verify: bool = True,
        range: ByteRange | tuple[int, int] | list[int] | None = None,
        version: int | None = None,
    ) -> Rows[EntryRow]: ...

    async def stat(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]: ...

    async def versions(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        authority: Authority | None = None,
    ) -> Versions: ...

    async def ls(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]: ...

    async def tree(
        self,
        path: str,
        max_depth: int | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]: ...

    async def write(
        self,
        entries: Iterable[Entry] | None = None,
        *,
        path: str | None = None,
        content: str | None = None,
        data: bytes | None = None,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        if_absent: bool = False,
        append: bool = False,
        parents: bool = False,
        executable: bool | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def edit(
        self,
        path: str | None = None,
        old: str | None = None,
        new: str | None = None,
        edits: list[EditOperation] | None = None,
        paths: Sequence[str] | None = None,
        replace_all: bool = False,
        *,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def delete(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        cascade: bool = True,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def restore(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        to: str | None = None,
        parents: bool = False,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def destroy(
        self,
        path: str = "/trash",
        *,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def accept_body(
        self,
        path: str,
        *,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def mkdir(
        self,
        path: str,
        *,
        parents: bool = False,
        exist_ok: bool = False,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def mkedge(
        self,
        edges: Sequence[Edge] | None = None,
        *,
        source: str | None = None,
        target: str | None = None,
        edge_type: str | None = None,
        provenance: AuthoredProvenance = "system",
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[EdgeChange]: ...

    async def rmedge(
        self,
        edges: Sequence[Edge] | None = None,
        *,
        source: str | None = None,
        target: str | None = None,
        edge_type: str | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[EdgeChange]: ...

    async def move(
        self,
        src: str | None = None,
        dest: str | None = None,
        moves: Sequence[TwoPathOperation | tuple[str, str]] | None = None,
        *,
        replace: bool = False,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        if_dest_vid: Vid | Literal["absent"] | None = None,
        if_dest_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def copy(
        self,
        src: str | None = None,
        dest: str | None = None,
        copies: Sequence[TwoPathOperation | tuple[str, str]] | None = None,
        *,
        replace: bool = False,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        if_dest_vid: Vid | Literal["absent"] | None = None,
        if_dest_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def chmod(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        executable: bool,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def glob(
        self,
        pattern: str,
        *,
        paths: Sequence[str] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        case_mode: CaseMode = "sensitive",
        kind: ObjectKind | None = None,
        max_count: int | None = None,
        after: str | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]: ...

    async def grep(
        self,
        pattern: str,
        *,
        paths: Sequence[str] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        case_mode: CaseMode = "sensitive",
        fixed_strings: bool = False,
        word_regexp: bool = False,
        invert_match: bool = False,
        before_context: int = 0,
        after_context: int = 0,
        output_mode: GrepOutputMode = "lines",
        max_count: int | None = None,
        allow_scan: bool = False,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[GrepHit]: ...

    async def search(
        self,
        query: str,
        *,
        limit: int = 10,
        paths: Sequence[str] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Ranking: ...

    async def traverse(
        self,
        method: str,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        depth: int | None = TRAVERSE_DEPTH_DEFAULT,
        edge_types: tuple[str, ...] = (),
        edge_types_not: tuple[str, ...] = (),
        minimal: bool = False,
        limit: int | None = TRAVERSE_LIMIT_DEFAULT,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Graph: ...

    async def cli(
        self,
        line: str,
        *,
        cwd: str = "/",
        stdin: bytes = b"",
        limits: Mapping[str, int] | None = None,
        authority: Authority | None = None,
    ) -> Run: ...

    async def exec(
        self,
        path: str,
        args: tuple[str, ...] | list[str] = (),
        *,
        arguments: dict[str, Any] | None = None,
        stdin: bytes | None = None,
        cwd: str = "/",
        env: Mapping[str, str] | None = None,
        authority: Authority | None = None,
    ) -> Run: ...

    async def grant(
        self,
        path: str,
        principal: str,
        level: GrantLevel,
        *,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Grants: ...

    async def revoke(
        self,
        path: str,
        principal: str,
        *,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Grants: ...

    async def grants(
        self,
        path: str,
        *,
        authority: Authority | None = None,
    ) -> Grants: ...

    async def set_posture(
        self,
        path: str,
        posture: Posture,
        *,
        authority: Authority | None = None,
    ) -> Grants: ...

    async def add_member(
        self,
        group: str,
        member: str,
        *,
        path: str = "/",
        authority: Authority | None = None,
    ) -> Grants: ...

    async def remove_member(
        self,
        group: str,
        member: str,
        *,
        path: str = "/",
        authority: Authority | None = None,
    ) -> Grants: ...


class ToolContextLifecycle:
    """Kernel-owned lifecycle controller for one running tool's :term:`context`."""

    __slots__ = (
        "_authority",
        "_call_context",
        "_cwd",
        "_ended",
        "_ended_signal",
        "_env",
        "_fs",
        "_in_flight",
        "_loop",
        "_loop_thread_id",
        "_session",
        "_wait_lock",
        "_waiters",
    )

    def __init__(
        self,
        *,
        fs: _VerbHost,
        authority: Authority,
        cwd: Path,
        env: Mapping[str, str] | None,
        session: SessionLabel | None,
        loop: asyncio.AbstractEventLoop,
        call_context: contextvars.Context,
    ) -> None:
        self._fs = fs
        self._authority = authority
        self._cwd = cwd
        self._env: Mapping[str, str] = MappingProxyType(dict(env) if env else {})
        self._session = session
        self._loop = loop
        self._loop_thread_id = threading.get_ident()
        self._call_context = call_context
        self._ended = False
        self._ended_signal = False
        self._in_flight: set[asyncio.Task[Any]] = set()
        self._wait_lock = threading.Lock()
        self._waiters: set[threading.Event] = set()

    def end(self) -> None:
        """End the context on the kernel's event loop, cancelling in-flight nested calls and waking waiting threads."""
        self._ended = True
        for task in list(self._in_flight):
            task.cancel()
        with self._wait_lock:
            self._ended_signal = True
            waiters = list(self._waiters)
            self._waiters.clear()
        for event in waiters:
            event.set()


class AsyncToolContext:
    """Asynchronous :term:`context` handed to an ``async def`` :term:`tool` for one call.

    Declare one parameter typed ``AsyncToolContext`` (at any position and under
    any name, optionally inside ``Annotated``) to read, search, and modify
    files as the caller who ran the tool. The context parameter is excluded
    from the tool's schema, manual, and options.

    Read-only call facts: ``authority`` (the caller's :class:`Authority`),
    ``cwd`` (the call's working directory :class:`Path`), ``env`` (an immutable
    mapping of environment variables), and ``session`` (the
    :class:`SessionLabel` bound when called through a :term:`session`, or
    ``None``).

    Verbs (29, matching the file system less ``authority``, with relative paths
    resolved against ``cwd`` and ``glob``/``grep``/``search`` defaulting to
    ``cwd``): ``read``, ``stat``, ``versions``, ``ls``, ``tree``, ``write``,
    ``edit``, ``delete``, ``restore``, ``destroy``, ``accept_body``, ``mkdir``,
    ``mkedge``, ``rmedge``, ``move``, ``copy``, ``chmod``, ``glob``, ``grep``,
    ``search``, ``traverse``, ``cli``, ``exec``, ``grant``, ``revoke``,
    ``grants``, ``set_posture``, ``add_member``, and ``remove_member``.

    When the tool's call ends (return, error, deadline, or cancellation), any
    in-flight nested ``await`` raises ``CancelledError``, and every subsequent
    verb call answers ``vfs.cancelled`` without reaching storage, policies, or
    the call log. A context guards against careless host code and is not a
    sandbox; it cannot be pickled, and ending it closes no file system or
    session.
    """

    __slots__ = ("_state",)
    _state: ToolContextLifecycle

    def __init__(self) -> None:
        """Refuse direct construction; VFS builds a fresh context for each tool call."""
        msg = "AsyncToolContext is created by VFS for a running tool call"
        raise TypeError(msg)

    @classmethod
    def _from_lifecycle(cls, state: ToolContextLifecycle) -> AsyncToolContext:
        ctx = object.__new__(cls)
        ctx._state = state
        return ctx

    @property
    def authority(self) -> Authority:
        """The :class:`Authority` the enclosing tool call was judged as."""
        return self._state._authority

    @property
    def cwd(self) -> Path:
        """The working directory :class:`Path` the enclosing tool call was started in."""
        return self._state._cwd

    @property
    def env(self) -> Mapping[str, str]:
        """Read-only mapping of environment variables passed to the enclosing ``exec`` call."""
        return self._state._env

    @property
    def session(self) -> SessionLabel | None:
        """The :class:`SessionLabel` bound when called through a session, or ``None``."""
        return self._state._session

    def __reduce__(self) -> NoReturn:
        raise TypeError(_UNPICKLABLE_DETAIL)

    # -------------------------------------------------------------------
    # reads
    # -------------------------------------------------------------------

    async def read(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: frozenset[str] | None = None,
        verify: bool = True,
        range: ByteRange | tuple[int, int] | list[int] | None = None,
        version: int | None = None,
    ) -> Rows[EntryRow]:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "read",
            Rows[EntryRow],
            lambda: self._state._fs.read(
                _join_opt_path(cwd, path),
                _join_path_seq(cwd, paths),
                columns=columns,
                authority=self._state._authority,
                verify=verify,
                range=range,
                version=version,
            ),
        )

    async def stat(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: frozenset[str] | None = None,
    ) -> Rows[EntryRow]:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "stat",
            Rows[EntryRow],
            lambda: self._state._fs.stat(
                _join_opt_path(cwd, path),
                _join_path_seq(cwd, paths),
                columns=columns,
                authority=self._state._authority,
            ),
        )

    async def versions(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
    ) -> Versions:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "versions",
            Versions,
            lambda: self._state._fs.versions(
                _join_opt_path(cwd, path),
                _join_path_seq(cwd, paths),
                after=after,
                limit=limit,
                authority=self._state._authority,
            ),
        )

    async def ls(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
    ) -> Rows[EntryRow]:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "ls",
            Rows[EntryRow],
            lambda: self._state._fs.ls(
                _join_opt_path(cwd, path),
                _join_path_seq(cwd, paths),
                after=after,
                limit=limit,
                columns=columns,
                authority=self._state._authority,
            ),
        )

    async def tree(
        self,
        path: str,
        max_depth: int | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
    ) -> Rows[EntryRow]:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "tree",
            Rows[EntryRow],
            lambda: self._state._fs.tree(
                _join_path(cwd, path),
                max_depth,
                after=after,
                limit=limit,
                columns=columns,
                authority=self._state._authority,
            ),
        )

    # -------------------------------------------------------------------
    # mutations
    # -------------------------------------------------------------------

    async def write(
        self,
        entries: Iterable[Entry] | None = None,
        *,
        path: str | None = None,
        content: str | None = None,
        data: bytes | None = None,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        if_absent: bool = False,
        append: bool = False,
        parents: bool = False,
        executable: bool | None = None,
        request_key: str | None = None,
    ) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "write",
            Rows[Change],
            lambda: self._state._fs.write(
                _join_entries(cwd, entries),
                path=_join_opt_path(cwd, path),
                content=content,
                data=data,
                if_vid=if_vid,
                if_vids=_join_vid_map(cwd, if_vids),
                if_absent=if_absent,
                append=append,
                parents=parents,
                executable=executable,
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    async def edit(
        self,
        path: str | None = None,
        old: str | None = None,
        new: str | None = None,
        edits: list[EditOperation] | None = None,
        paths: Sequence[str] | None = None,
        replace_all: bool = False,
        *,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
    ) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "edit",
            Rows[Change],
            lambda: self._state._fs.edit(
                _join_opt_path(cwd, path),
                old,
                new,
                edits,
                _join_path_seq(cwd, paths),
                replace_all,
                if_vid=if_vid,
                if_vids=_join_vid_map(cwd, if_vids),
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    async def delete(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        cascade: bool = True,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
    ) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "delete",
            Rows[Change],
            lambda: self._state._fs.delete(
                _join_opt_path(cwd, path),
                _join_path_seq(cwd, paths),
                cascade=cascade,
                if_vid=if_vid,
                if_vids=_join_vid_map(cwd, if_vids),
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    async def restore(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        to: str | None = None,
        parents: bool = False,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
    ) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "restore",
            Rows[Change],
            lambda: self._state._fs.restore(
                _join_opt_path(cwd, path),
                _join_path_seq(cwd, paths),
                to=_join_opt_path(cwd, to),
                parents=parents,
                if_vid=if_vid,
                if_vids=_join_vid_map(cwd, if_vids),
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    async def destroy(self, path: str = "/trash") -> Rows[Change]:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "destroy",
            Rows[Change],
            lambda: self._state._fs.destroy(_join_path(cwd, path), authority=self._state._authority),
        )

    async def accept_body(self, path: str) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "accept_body",
            Rows[Change],
            lambda: self._state._fs.accept_body(_join_path(cwd, path), authority=self._state._authority),
        )

    async def mkdir(
        self,
        path: str,
        *,
        parents: bool = False,
        exist_ok: bool = False,
        request_key: str | None = None,
    ) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "mkdir",
            Rows[Change],
            lambda: self._state._fs.mkdir(
                _join_path(cwd, path),
                parents=parents,
                exist_ok=exist_ok,
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    async def mkedge(
        self,
        edges: Sequence[Edge] | None = None,
        *,
        source: str | None = None,
        target: str | None = None,
        edge_type: str | None = None,
        provenance: AuthoredProvenance = "system",
        request_key: str | None = None,
    ) -> Rows[EdgeChange]:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "mkedge",
            Rows[EdgeChange],
            lambda: self._state._fs.mkedge(
                _join_edges(cwd, edges),
                source=_join_opt_path(cwd, source),
                target=_join_opt_path(cwd, target),
                edge_type=edge_type,
                provenance=provenance,
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    async def rmedge(
        self,
        edges: Sequence[Edge] | None = None,
        *,
        source: str | None = None,
        target: str | None = None,
        edge_type: str | None = None,
        request_key: str | None = None,
    ) -> Rows[EdgeChange]:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "rmedge",
            Rows[EdgeChange],
            lambda: self._state._fs.rmedge(
                _join_edges(cwd, edges),
                source=_join_opt_path(cwd, source),
                target=_join_opt_path(cwd, target),
                edge_type=edge_type,
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    async def move(
        self,
        src: str | None = None,
        dest: str | None = None,
        moves: Sequence[TwoPathOperation | tuple[str, str]] | None = None,
        *,
        replace: bool = False,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        if_dest_vid: Vid | Literal["absent"] | None = None,
        if_dest_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
    ) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "move",
            Rows[Change],
            lambda: self._state._fs.move(
                _join_opt_path(cwd, src),
                _join_opt_path(cwd, dest),
                _join_pairs(cwd, moves),
                replace=replace,
                if_vid=if_vid,
                if_vids=_join_vid_map(cwd, if_vids),
                if_dest_vid=if_dest_vid,
                if_dest_vids=_join_vid_map(cwd, if_dest_vids),
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    async def copy(
        self,
        src: str | None = None,
        dest: str | None = None,
        copies: Sequence[TwoPathOperation | tuple[str, str]] | None = None,
        *,
        replace: bool = False,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        if_dest_vid: Vid | Literal["absent"] | None = None,
        if_dest_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
    ) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "copy",
            Rows[Change],
            lambda: self._state._fs.copy(
                _join_opt_path(cwd, src),
                _join_opt_path(cwd, dest),
                _join_pairs(cwd, copies),
                replace=replace,
                if_vid=if_vid,
                if_vids=_join_vid_map(cwd, if_vids),
                if_dest_vid=if_dest_vid,
                if_dest_vids=_join_vid_map(cwd, if_dest_vids),
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    async def chmod(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        executable: bool,
    ) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "chmod",
            Rows[Change],
            lambda: self._state._fs.chmod(
                _join_opt_path(cwd, path),
                _join_path_seq(cwd, paths),
                executable=executable,
                authority=self._state._authority,
            ),
        )

    # -------------------------------------------------------------------
    # find and execution
    # -------------------------------------------------------------------

    async def glob(
        self,
        pattern: str,
        *,
        paths: Sequence[str] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        case_mode: CaseMode = "sensitive",
        kind: ObjectKind | None = None,
        max_count: int | None = None,
        after: str | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
    ) -> Rows[EntryRow]:
        cwd = str(self._state._cwd)
        scoped = (cwd,) if paths is None else _join_path_seq(cwd, paths)
        return await _run_async(
            self._state,
            "glob",
            Rows[EntryRow],
            lambda: self._state._fs.glob(
                pattern,
                paths=scoped,
                ext=ext,
                ext_not=ext_not,
                globs_not=globs_not,
                case_mode=case_mode,
                kind=kind,
                max_count=max_count,
                after=after,
                limit=limit,
                columns=columns,
                authority=self._state._authority,
            ),
        )

    async def grep(
        self,
        pattern: str,
        *,
        paths: Sequence[str] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        case_mode: CaseMode = "sensitive",
        fixed_strings: bool = False,
        word_regexp: bool = False,
        invert_match: bool = False,
        before_context: int = 0,
        after_context: int = 0,
        output_mode: GrepOutputMode = "lines",
        max_count: int | None = None,
        allow_scan: bool = False,
        columns: frozenset[str] | None = None,
    ) -> Rows[GrepHit]:
        cwd = str(self._state._cwd)
        scoped = (cwd,) if paths is None else _join_path_seq(cwd, paths)
        return await _run_async(
            self._state,
            "grep",
            Rows[GrepHit],
            lambda: self._state._fs.grep(
                pattern,
                paths=scoped,
                ext=ext,
                ext_not=ext_not,
                globs=globs,
                globs_not=globs_not,
                case_mode=case_mode,
                fixed_strings=fixed_strings,
                word_regexp=word_regexp,
                invert_match=invert_match,
                before_context=before_context,
                after_context=after_context,
                output_mode=output_mode,
                max_count=max_count,
                allow_scan=allow_scan,
                columns=columns,
                authority=self._state._authority,
            ),
        )

    async def search(
        self,
        query: str,
        *,
        limit: int = 10,
        paths: Sequence[str] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        columns: frozenset[str] | None = None,
    ) -> Ranking:
        cwd = str(self._state._cwd)
        scoped = (cwd,) if paths is None else _join_path_seq(cwd, paths)
        return await _run_async(
            self._state,
            "search",
            Ranking,
            lambda: self._state._fs.search(
                query,
                limit=limit,
                paths=scoped,
                ext=ext,
                ext_not=ext_not,
                globs=globs,
                globs_not=globs_not,
                columns=columns,
                authority=self._state._authority,
            ),
        )

    async def traverse(
        self,
        method: str,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        depth: int | None = TRAVERSE_DEPTH_DEFAULT,
        edge_types: tuple[str, ...] = (),
        edge_types_not: tuple[str, ...] = (),
        minimal: bool = False,
        limit: int | None = TRAVERSE_LIMIT_DEFAULT,
        columns: frozenset[str] | None = None,
    ) -> Graph:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "traverse",
            Graph,
            lambda: self._state._fs.traverse(
                method,
                _join_opt_path(cwd, path),
                _join_path_seq(cwd, paths),
                depth=depth,
                edge_types=edge_types,
                edge_types_not=edge_types_not,
                minimal=minimal,
                limit=limit,
                columns=columns,
                authority=self._state._authority,
            ),
        )

    async def cli(
        self,
        line: str,
        *,
        cwd: str = ".",
        stdin: bytes = b"",
        limits: Mapping[str, int] | None = None,
    ) -> Run:
        base_cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "cli",
            Run,
            lambda: self._state._fs.cli(
                line,
                cwd=_join_path(base_cwd, cwd),
                stdin=stdin,
                limits=limits,
                authority=self._state._authority,
            ),
        )

    async def exec(
        self,
        path: str,
        args: tuple[str, ...] | list[str] = (),
        *,
        arguments: dict[str, Any] | None = None,
        stdin: bytes | None = None,
        cwd: str = ".",
        env: Mapping[str, str] | None = None,
    ) -> Run:
        base_cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "exec",
            Run,
            lambda: self._state._fs.exec(
                _join_path(base_cwd, path),
                args,
                arguments=arguments,
                stdin=stdin,
                cwd=_join_path(base_cwd, cwd),
                env=env,
                authority=self._state._authority,
            ),
        )

    # -------------------------------------------------------------------
    # grants
    # -------------------------------------------------------------------

    async def grant(
        self,
        path: str,
        principal: str,
        level: GrantLevel,
        *,
        request_key: str | None = None,
    ) -> Grants:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "grant",
            Grants,
            lambda: self._state._fs.grant(
                _join_path(cwd, path),
                principal,
                level,
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    async def revoke(
        self,
        path: str,
        principal: str,
        *,
        request_key: str | None = None,
    ) -> Grants:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "revoke",
            Grants,
            lambda: self._state._fs.revoke(
                _join_path(cwd, path),
                principal,
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    async def grants(self, path: str) -> Grants:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "grants",
            Grants,
            lambda: self._state._fs.grants(_join_path(cwd, path), authority=self._state._authority),
        )

    async def set_posture(self, path: str, posture: Posture) -> Grants:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "set_posture",
            Grants,
            lambda: self._state._fs.set_posture(_join_path(cwd, path), posture, authority=self._state._authority),
        )

    async def add_member(self, group: str, member: str, *, path: str = "/") -> Grants:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "add_member",
            Grants,
            lambda: self._state._fs.add_member(
                group, member, path=_join_path(cwd, path), authority=self._state._authority
            ),
        )

    async def remove_member(self, group: str, member: str, *, path: str = "/") -> Grants:
        cwd = str(self._state._cwd)
        return await _run_async(
            self._state,
            "remove_member",
            Grants,
            lambda: self._state._fs.remove_member(
                group, member, path=_join_path(cwd, path), authority=self._state._authority
            ),
        )


class ToolContext:
    """Blocking :term:`context` handed to a plain ``def`` :term:`tool` for one call.

    Declare one parameter typed ``ToolContext`` (at any position and under any
    name, optionally inside ``Annotated``) to read, search, and modify files as
    the caller who ran the tool. Each verb hands its coroutine to the kernel's
    event loop and blocks until the answer returns or the enclosing call ends.
    Calling a verb on the kernel's own event-loop thread answers ``vfs.invalid``
    without waiting.

    Read-only call facts: ``authority`` (the caller's :class:`Authority`),
    ``cwd`` (the call's working directory :class:`Path`), ``env`` (an immutable
    mapping of environment variables), and ``session`` (the
    :class:`SessionLabel` bound when called through a :term:`session`, or
    ``None``).

    Verbs (29, matching the file system less ``authority``, with relative paths
    resolved against ``cwd`` and ``glob``/``grep``/``search`` defaulting to
    ``cwd``): ``read``, ``stat``, ``versions``, ``ls``, ``tree``, ``write``,
    ``edit``, ``delete``, ``restore``, ``destroy``, ``accept_body``, ``mkdir``,
    ``mkedge``, ``rmedge``, ``move``, ``copy``, ``chmod``, ``glob``, ``grep``,
    ``search``, ``traverse``, ``cli``, ``exec``, ``grant``, ``revoke``,
    ``grants``, ``set_posture``, ``add_member``, and ``remove_member``.

    When the tool's call ends (return, error, deadline, or cancellation), any
    waiting verb returns ``vfs.cancelled`` immediately while its cancelled work
    unwinds on the loop, and every subsequent verb answers ``vfs.cancelled``
    without reaching storage, policies, or the call log. A context guards
    against careless host code and is not a sandbox; it cannot be pickled, and
    ending it closes no file system or session.
    """

    __slots__ = ("_state",)
    _state: ToolContextLifecycle

    def __init__(self) -> None:
        """Refuse direct construction; VFS builds a fresh context for each tool call."""
        msg = "ToolContext is created by VFS for a running tool call"
        raise TypeError(msg)

    @classmethod
    def _from_lifecycle(cls, state: ToolContextLifecycle) -> ToolContext:
        ctx = object.__new__(cls)
        ctx._state = state
        return ctx

    @property
    def authority(self) -> Authority:
        """The :class:`Authority` the enclosing tool call was judged as."""
        return self._state._authority

    @property
    def cwd(self) -> Path:
        """The working directory :class:`Path` the enclosing tool call was started in."""
        return self._state._cwd

    @property
    def env(self) -> Mapping[str, str]:
        """Read-only mapping of environment variables passed to the enclosing ``exec`` call."""
        return self._state._env

    @property
    def session(self) -> SessionLabel | None:
        """The :class:`SessionLabel` bound when called through a session, or ``None``."""
        return self._state._session

    def __reduce__(self) -> NoReturn:
        raise TypeError(_UNPICKLABLE_DETAIL)

    # -------------------------------------------------------------------
    # reads
    # -------------------------------------------------------------------

    def read(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: frozenset[str] | None = None,
        verify: bool = True,
        range: ByteRange | tuple[int, int] | list[int] | None = None,
        version: int | None = None,
    ) -> Rows[EntryRow]:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "read",
            Rows[EntryRow],
            lambda: self._state._fs.read(
                _join_opt_path(cwd, path),
                _join_path_seq(cwd, paths),
                columns=columns,
                authority=self._state._authority,
                verify=verify,
                range=range,
                version=version,
            ),
        )

    def stat(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: frozenset[str] | None = None,
    ) -> Rows[EntryRow]:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "stat",
            Rows[EntryRow],
            lambda: self._state._fs.stat(
                _join_opt_path(cwd, path),
                _join_path_seq(cwd, paths),
                columns=columns,
                authority=self._state._authority,
            ),
        )

    def versions(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
    ) -> Versions:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "versions",
            Versions,
            lambda: self._state._fs.versions(
                _join_opt_path(cwd, path),
                _join_path_seq(cwd, paths),
                after=after,
                limit=limit,
                authority=self._state._authority,
            ),
        )

    def ls(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
    ) -> Rows[EntryRow]:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "ls",
            Rows[EntryRow],
            lambda: self._state._fs.ls(
                _join_opt_path(cwd, path),
                _join_path_seq(cwd, paths),
                after=after,
                limit=limit,
                columns=columns,
                authority=self._state._authority,
            ),
        )

    def tree(
        self,
        path: str,
        max_depth: int | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
    ) -> Rows[EntryRow]:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "tree",
            Rows[EntryRow],
            lambda: self._state._fs.tree(
                _join_path(cwd, path),
                max_depth,
                after=after,
                limit=limit,
                columns=columns,
                authority=self._state._authority,
            ),
        )

    # -------------------------------------------------------------------
    # mutations
    # -------------------------------------------------------------------

    def write(
        self,
        entries: Iterable[Entry] | None = None,
        *,
        path: str | None = None,
        content: str | None = None,
        data: bytes | None = None,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        if_absent: bool = False,
        append: bool = False,
        parents: bool = False,
        executable: bool | None = None,
        request_key: str | None = None,
    ) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "write",
            Rows[Change],
            lambda: self._state._fs.write(
                _join_entries(cwd, entries),
                path=_join_opt_path(cwd, path),
                content=content,
                data=data,
                if_vid=if_vid,
                if_vids=_join_vid_map(cwd, if_vids),
                if_absent=if_absent,
                append=append,
                parents=parents,
                executable=executable,
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    def edit(
        self,
        path: str | None = None,
        old: str | None = None,
        new: str | None = None,
        edits: list[EditOperation] | None = None,
        paths: Sequence[str] | None = None,
        replace_all: bool = False,
        *,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
    ) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "edit",
            Rows[Change],
            lambda: self._state._fs.edit(
                _join_opt_path(cwd, path),
                old,
                new,
                edits,
                _join_path_seq(cwd, paths),
                replace_all,
                if_vid=if_vid,
                if_vids=_join_vid_map(cwd, if_vids),
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    def delete(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        cascade: bool = True,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
    ) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "delete",
            Rows[Change],
            lambda: self._state._fs.delete(
                _join_opt_path(cwd, path),
                _join_path_seq(cwd, paths),
                cascade=cascade,
                if_vid=if_vid,
                if_vids=_join_vid_map(cwd, if_vids),
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    def restore(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        to: str | None = None,
        parents: bool = False,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
    ) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "restore",
            Rows[Change],
            lambda: self._state._fs.restore(
                _join_opt_path(cwd, path),
                _join_path_seq(cwd, paths),
                to=_join_opt_path(cwd, to),
                parents=parents,
                if_vid=if_vid,
                if_vids=_join_vid_map(cwd, if_vids),
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    def destroy(self, path: str = "/trash") -> Rows[Change]:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "destroy",
            Rows[Change],
            lambda: self._state._fs.destroy(_join_path(cwd, path), authority=self._state._authority),
        )

    def accept_body(self, path: str) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "accept_body",
            Rows[Change],
            lambda: self._state._fs.accept_body(_join_path(cwd, path), authority=self._state._authority),
        )

    def mkdir(
        self,
        path: str,
        *,
        parents: bool = False,
        exist_ok: bool = False,
        request_key: str | None = None,
    ) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "mkdir",
            Rows[Change],
            lambda: self._state._fs.mkdir(
                _join_path(cwd, path),
                parents=parents,
                exist_ok=exist_ok,
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    def mkedge(
        self,
        edges: Sequence[Edge] | None = None,
        *,
        source: str | None = None,
        target: str | None = None,
        edge_type: str | None = None,
        provenance: AuthoredProvenance = "system",
        request_key: str | None = None,
    ) -> Rows[EdgeChange]:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "mkedge",
            Rows[EdgeChange],
            lambda: self._state._fs.mkedge(
                _join_edges(cwd, edges),
                source=_join_opt_path(cwd, source),
                target=_join_opt_path(cwd, target),
                edge_type=edge_type,
                provenance=provenance,
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    def rmedge(
        self,
        edges: Sequence[Edge] | None = None,
        *,
        source: str | None = None,
        target: str | None = None,
        edge_type: str | None = None,
        request_key: str | None = None,
    ) -> Rows[EdgeChange]:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "rmedge",
            Rows[EdgeChange],
            lambda: self._state._fs.rmedge(
                _join_edges(cwd, edges),
                source=_join_opt_path(cwd, source),
                target=_join_opt_path(cwd, target),
                edge_type=edge_type,
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    def move(
        self,
        src: str | None = None,
        dest: str | None = None,
        moves: Sequence[TwoPathOperation | tuple[str, str]] | None = None,
        *,
        replace: bool = False,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        if_dest_vid: Vid | Literal["absent"] | None = None,
        if_dest_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
    ) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "move",
            Rows[Change],
            lambda: self._state._fs.move(
                _join_opt_path(cwd, src),
                _join_opt_path(cwd, dest),
                _join_pairs(cwd, moves),
                replace=replace,
                if_vid=if_vid,
                if_vids=_join_vid_map(cwd, if_vids),
                if_dest_vid=if_dest_vid,
                if_dest_vids=_join_vid_map(cwd, if_dest_vids),
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    def copy(
        self,
        src: str | None = None,
        dest: str | None = None,
        copies: Sequence[TwoPathOperation | tuple[str, str]] | None = None,
        *,
        replace: bool = False,
        if_vid: Vid | Literal["absent"] | None = None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        if_dest_vid: Vid | Literal["absent"] | None = None,
        if_dest_vids: Mapping[str, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
    ) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "copy",
            Rows[Change],
            lambda: self._state._fs.copy(
                _join_opt_path(cwd, src),
                _join_opt_path(cwd, dest),
                _join_pairs(cwd, copies),
                replace=replace,
                if_vid=if_vid,
                if_vids=_join_vid_map(cwd, if_vids),
                if_dest_vid=if_dest_vid,
                if_dest_vids=_join_vid_map(cwd, if_dest_vids),
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    def chmod(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        executable: bool,
    ) -> Rows[Change]:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "chmod",
            Rows[Change],
            lambda: self._state._fs.chmod(
                _join_opt_path(cwd, path),
                _join_path_seq(cwd, paths),
                executable=executable,
                authority=self._state._authority,
            ),
        )

    # -------------------------------------------------------------------
    # find and execution
    # -------------------------------------------------------------------

    def glob(
        self,
        pattern: str,
        *,
        paths: Sequence[str] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        case_mode: CaseMode = "sensitive",
        kind: ObjectKind | None = None,
        max_count: int | None = None,
        after: str | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
    ) -> Rows[EntryRow]:
        cwd = str(self._state._cwd)
        scoped = (cwd,) if paths is None else _join_path_seq(cwd, paths)
        return _run_sync(
            self._state,
            "glob",
            Rows[EntryRow],
            lambda: self._state._fs.glob(
                pattern,
                paths=scoped,
                ext=ext,
                ext_not=ext_not,
                globs_not=globs_not,
                case_mode=case_mode,
                kind=kind,
                max_count=max_count,
                after=after,
                limit=limit,
                columns=columns,
                authority=self._state._authority,
            ),
        )

    def grep(
        self,
        pattern: str,
        *,
        paths: Sequence[str] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        case_mode: CaseMode = "sensitive",
        fixed_strings: bool = False,
        word_regexp: bool = False,
        invert_match: bool = False,
        before_context: int = 0,
        after_context: int = 0,
        output_mode: GrepOutputMode = "lines",
        max_count: int | None = None,
        allow_scan: bool = False,
        columns: frozenset[str] | None = None,
    ) -> Rows[GrepHit]:
        cwd = str(self._state._cwd)
        scoped = (cwd,) if paths is None else _join_path_seq(cwd, paths)
        return _run_sync(
            self._state,
            "grep",
            Rows[GrepHit],
            lambda: self._state._fs.grep(
                pattern,
                paths=scoped,
                ext=ext,
                ext_not=ext_not,
                globs=globs,
                globs_not=globs_not,
                case_mode=case_mode,
                fixed_strings=fixed_strings,
                word_regexp=word_regexp,
                invert_match=invert_match,
                before_context=before_context,
                after_context=after_context,
                output_mode=output_mode,
                max_count=max_count,
                allow_scan=allow_scan,
                columns=columns,
                authority=self._state._authority,
            ),
        )

    def search(
        self,
        query: str,
        *,
        limit: int = 10,
        paths: Sequence[str] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        columns: frozenset[str] | None = None,
    ) -> Ranking:
        cwd = str(self._state._cwd)
        scoped = (cwd,) if paths is None else _join_path_seq(cwd, paths)
        return _run_sync(
            self._state,
            "search",
            Ranking,
            lambda: self._state._fs.search(
                query,
                limit=limit,
                paths=scoped,
                ext=ext,
                ext_not=ext_not,
                globs=globs,
                globs_not=globs_not,
                columns=columns,
                authority=self._state._authority,
            ),
        )

    def traverse(
        self,
        method: str,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        depth: int | None = TRAVERSE_DEPTH_DEFAULT,
        edge_types: tuple[str, ...] = (),
        edge_types_not: tuple[str, ...] = (),
        minimal: bool = False,
        limit: int | None = TRAVERSE_LIMIT_DEFAULT,
        columns: frozenset[str] | None = None,
    ) -> Graph:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "traverse",
            Graph,
            lambda: self._state._fs.traverse(
                method,
                _join_opt_path(cwd, path),
                _join_path_seq(cwd, paths),
                depth=depth,
                edge_types=edge_types,
                edge_types_not=edge_types_not,
                minimal=minimal,
                limit=limit,
                columns=columns,
                authority=self._state._authority,
            ),
        )

    def cli(
        self,
        line: str,
        *,
        cwd: str = ".",
        stdin: bytes = b"",
        limits: Mapping[str, int] | None = None,
    ) -> Run:
        base_cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "cli",
            Run,
            lambda: self._state._fs.cli(
                line,
                cwd=_join_path(base_cwd, cwd),
                stdin=stdin,
                limits=limits,
                authority=self._state._authority,
            ),
        )

    def exec(
        self,
        path: str,
        args: tuple[str, ...] | list[str] = (),
        *,
        arguments: dict[str, Any] | None = None,
        stdin: bytes | None = None,
        cwd: str = ".",
        env: Mapping[str, str] | None = None,
    ) -> Run:
        base_cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "exec",
            Run,
            lambda: self._state._fs.exec(
                _join_path(base_cwd, path),
                args,
                arguments=arguments,
                stdin=stdin,
                cwd=_join_path(base_cwd, cwd),
                env=env,
                authority=self._state._authority,
            ),
        )

    # -------------------------------------------------------------------
    # grants
    # -------------------------------------------------------------------

    def grant(
        self,
        path: str,
        principal: str,
        level: GrantLevel,
        *,
        request_key: str | None = None,
    ) -> Grants:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "grant",
            Grants,
            lambda: self._state._fs.grant(
                _join_path(cwd, path),
                principal,
                level,
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    def revoke(
        self,
        path: str,
        principal: str,
        *,
        request_key: str | None = None,
    ) -> Grants:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "revoke",
            Grants,
            lambda: self._state._fs.revoke(
                _join_path(cwd, path),
                principal,
                request_key=request_key,
                authority=self._state._authority,
            ),
        )

    def grants(self, path: str) -> Grants:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "grants",
            Grants,
            lambda: self._state._fs.grants(_join_path(cwd, path), authority=self._state._authority),
        )

    def set_posture(self, path: str, posture: Posture) -> Grants:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "set_posture",
            Grants,
            lambda: self._state._fs.set_posture(_join_path(cwd, path), posture, authority=self._state._authority),
        )

    def add_member(self, group: str, member: str, *, path: str = "/") -> Grants:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "add_member",
            Grants,
            lambda: self._state._fs.add_member(
                group, member, path=_join_path(cwd, path), authority=self._state._authority
            ),
        )

    def remove_member(self, group: str, member: str, *, path: str = "/") -> Grants:
        cwd = str(self._state._cwd)
        return _run_sync(
            self._state,
            "remove_member",
            Grants,
            lambda: self._state._fs.remove_member(
                group, member, path=_join_path(cwd, path), authority=self._state._authority
            ),
        )


@overload
def build_tool_context(
    *,
    fs: _VerbHost,
    authority: Authority,
    cwd: Path,
    env: Mapping[str, str] | None,
    session: SessionLabel | None,
    is_async: Literal[True],
    loop: asyncio.AbstractEventLoop,
    call_context: contextvars.Context | None = None,
) -> tuple[AsyncToolContext, ToolContextLifecycle]: ...


@overload
def build_tool_context(
    *,
    fs: _VerbHost,
    authority: Authority,
    cwd: Path,
    env: Mapping[str, str] | None,
    session: SessionLabel | None,
    is_async: Literal[False],
    loop: asyncio.AbstractEventLoop,
    call_context: contextvars.Context | None = None,
) -> tuple[ToolContext, ToolContextLifecycle]: ...


@overload
def build_tool_context(
    *,
    fs: _VerbHost,
    authority: Authority,
    cwd: Path,
    env: Mapping[str, str] | None,
    session: SessionLabel | None,
    is_async: bool,
    loop: asyncio.AbstractEventLoop,
    call_context: contextvars.Context | None = None,
) -> tuple[ToolContext | AsyncToolContext, ToolContextLifecycle]: ...


def build_tool_context(
    *,
    fs: _VerbHost,
    authority: Authority,
    cwd: Path,
    env: Mapping[str, str] | None,
    session: SessionLabel | None,
    is_async: bool,
    loop: asyncio.AbstractEventLoop,
    call_context: contextvars.Context | None = None,
) -> tuple[ToolContext | AsyncToolContext, ToolContextLifecycle]:
    """Construct a paired ``(context, lifecycle)`` for one host tool invocation."""
    snapshot = call_context if call_context is not None else contextvars.copy_context()
    state = ToolContextLifecycle(
        fs=fs,
        authority=authority,
        cwd=cwd,
        env=env,
        session=session,
        loop=loop,
        call_context=snapshot,
    )
    ctx: ToolContext | AsyncToolContext = (
        AsyncToolContext._from_lifecycle(state) if is_async else ToolContext._from_lifecycle(state)
    )
    return ctx, state


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _refusal_answer(op: str, answer_type: type[A], kind: ErrorKind, detail: str) -> A:
    """Build a refusal answer of *answer_type* for *op*, lifting ``Run`` exit codes."""
    raw = refused(op, classified(kind, detail=detail), answer=answer_type)
    if answer_type is Run:
        assert isinstance(raw, Run)
        return as_answer(run_of(raw), answer_type)
    return raw


async def _run_async(
    state: ToolContextLifecycle,
    op: str,
    answer_type: type[A],
    coro_factory: Callable[[], Coroutine[Any, Any, A]],
) -> A:
    """Run one nested verb for :class:`AsyncToolContext`, tracking it for end-of-call cancellation."""
    if state._ended:
        return _refusal_answer(op, answer_type, ErrorKind.cancelled, _ENDED_DETAIL)

    task = state._loop.create_task(coro_factory(), context=state._call_context.copy())
    state._in_flight.add(task)
    try:
        return await task
    finally:
        state._in_flight.discard(task)


def _run_sync(
    state: ToolContextLifecycle,
    op: str,
    answer_type: type[A],
    coro_factory: Callable[[], Coroutine[Any, Any, A]],
) -> A:
    """Submit one nested verb from a plain tool thread to the kernel's loop and block until completion or end."""
    if threading.get_ident() == state._loop_thread_id:
        if state._ended:
            return _refusal_answer(op, answer_type, ErrorKind.cancelled, _ENDED_DETAIL)
        return _refusal_answer(op, answer_type, ErrorKind.invalid, _LOOP_THREAD_DETAIL)

    done = threading.Event()
    box: list[tuple[bool, Any]] = []

    with state._wait_lock:
        if state._ended_signal:
            return _refusal_answer(op, answer_type, ErrorKind.cancelled, _ENDED_DETAIL)
        state._waiters.add(done)

    def _start_on_loop() -> None:
        if state._ended:
            return

        task = state._loop.create_task(coro_factory(), context=state._call_context.copy())
        state._in_flight.add(task)

        def _on_done(finished: asyncio.Task[A]) -> None:
            state._in_flight.discard(finished)
            if not done.is_set():
                if finished.cancelled():
                    box.append((True, _refusal_answer(op, answer_type, ErrorKind.cancelled, _ENDED_DETAIL)))
                elif (exc := finished.exception()) is not None:
                    box.append((False, exc))
                else:
                    box.append((True, finished.result()))
                done.set()

        task.add_done_callback(_on_done)

    try:
        try:
            state._loop.call_soon_threadsafe(_start_on_loop)
        except RuntimeError:
            return _refusal_answer(op, answer_type, ErrorKind.cancelled, _ENDED_DETAIL)
        done.wait()
    finally:
        with state._wait_lock:
            state._waiters.discard(done)

    if not box:
        return _refusal_answer(op, answer_type, ErrorKind.cancelled, _ENDED_DETAIL)
    ok, payload = box[0]
    if not ok:
        raise payload
    return payload


def _join_path(cwd: str, raw: str) -> str:
    """Join a non-empty relative path string against *cwd*; leave absolute, empty, or non-string inputs untouched."""
    if not isinstance(raw, str) or not raw or raw.startswith("/"):
        return raw
    return absolute_from_cwd(cwd, raw)


def _join_opt_path(cwd: str, raw: str | None) -> str | None:
    """Join an optional path string against *cwd*."""
    if raw is None:
        return None
    return _join_path(cwd, raw)


def _join_path_seq(cwd: str, raw: Sequence[str] | None) -> Sequence[str] | None:
    """Join relative path items in *raw* against *cwd* in one pass without copying all-absolute sequences."""
    if raw is None or isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        return raw
    if all(not isinstance(item, str) or not item or item.startswith("/") for item in raw):
        return raw
    return [_join_path(cwd, item) for item in raw]


def _join_entries(cwd: str, entries: Iterable[Entry] | None) -> Iterable[Entry] | None:
    """Join relative ``Entry.path`` fields against *cwd* in one pass without copying all-absolute batches."""
    if entries is None or isinstance(entries, (str, bytes)) or not isinstance(entries, Iterable):
        return entries
    if isinstance(entries, Sequence):
        needs_copy = any(
            isinstance(item, Entry) and isinstance(item.path, str) and bool(item.path) and not item.path.startswith("/")
            for item in entries
        )
        if not needs_copy:
            return entries
    out: list[Entry] = []
    for item in entries:
        if isinstance(item, Entry) and isinstance(item.path, str) and item.path and not item.path.startswith("/"):
            joined = absolute_from_cwd(cwd, item.path)
            resolved = resolve_path(joined)
            if resolved.path is not None:
                out.append(item.model_copy(update={"path": resolved.path, "name": resolved.path.name}))
            else:
                out.append(item.model_copy(update={"path": joined}))
        else:
            out.append(item)
    return out


def _join_edges(cwd: str, edges: Sequence[Edge] | None) -> Sequence[Edge] | None:
    """Join relative ``Edge.source`` and ``Edge.target`` fields against *cwd* in one pass."""
    if edges is None or isinstance(edges, (str, bytes)) or not isinstance(edges, Sequence):
        return edges
    out: list[Any] = []
    changed = False
    for item in edges:
        if isinstance(item, Edge):
            ns = _join_path(cwd, item.source)
            nt = _join_path(cwd, item.target)
            if ns != item.source or nt != item.target:
                changed = True
                out.append(item.model_copy(update={"source": ns, "target": nt}))
            else:
                out.append(item)
        else:
            out.append(item)
    return out if changed else edges


def _join_pairs(
    cwd: str,
    pairs: Sequence[TwoPathOperation | tuple[str, str]] | None,
) -> Sequence[TwoPathOperation | tuple[str, str]] | None:
    """Join relative ``(src, dest)`` pairs against *cwd* in one pass."""
    if pairs is None or isinstance(pairs, (str, bytes)) or not isinstance(pairs, Sequence):
        return pairs
    out: list[Any] = []
    changed = False
    for item in pairs:
        if isinstance(item, TwoPathOperation):
            ns = _join_path(cwd, item.src)
            nd = _join_path(cwd, item.dest)
            if ns != item.src or nd != item.dest:
                changed = True
                out.append(TwoPathOperation(ns, nd))
            else:
                out.append(item)
        elif isinstance(item, tuple) and len(item) == 2:
            ns = _join_path(cwd, item[0])
            nd = _join_path(cwd, item[1])
            if ns != item[0] or nd != item[1]:
                changed = True
                out.append((ns, nd))
            else:
                out.append(item)
        else:
            out.append(item)
    return out if changed else pairs


def _join_vid_map(
    cwd: str,
    vids: Mapping[str, Vid | Literal["absent"]] | None,
) -> Mapping[str, Vid | Literal["absent"]] | None:
    """Join relative keys of ``if_vids`` / ``if_dest_vids`` against *cwd* while preserving duplicate-key conflicts."""
    if vids is None or not isinstance(vids, Mapping):
        return vids
    if all(not isinstance(key, str) or not key or key.startswith("/") for key in vids):
        return vids
    out: dict[str, Vid | Literal["absent"]] = {}
    for key, val in vids.items():
        if isinstance(key, str) and key and not key.startswith("/"):
            joined = absolute_from_cwd(cwd, key)
            if joined in out:
                alt = f"/{key}" if cwd == "/" else f"{cwd}/{key}"
                out[alt if alt not in out else key] = val
            else:
                out[joined] = val
        else:
            out[key] = val
    return out
