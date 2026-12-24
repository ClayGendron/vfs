"""Per-call execution contexts handed to host tools: :class:`ToolContext` and :class:`AsyncToolContext`.

A registered :term:`tool` that needs to read, search, or modify files declares
one parameter annotated as :class:`ToolContext` (for a plain ``def`` function)
or :class:`AsyncToolContext` (for an ``async def`` function). The parameter is
omitted from the tool's schema, manual, and options. For each call, VFS hands
the function a fresh :term:`context` carrying the 29 verbs of the file system
as the caller of that call. A relative path is joined to ``ctx.cwd`` however
it is spelt: as a string argument, as the path of an :class:`Entry` or as an
end of an :class:`Edge`, so ``Entry(path="x")`` names ``x`` beneath the tool's
working directory, as ``path="x"`` does, and ``..`` stops at ``/`` by both. A
:class:`~vfs.paths.Path` value is absolute. Outside a tool a relative path
names a place beneath ``/``.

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

import asyncio
import contextlib
import contextvars
import logging
import threading
from collections.abc import Callable, Coroutine, Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Generic, Literal, NamedTuple, NoReturn, Protocol, TypeVar, overload

from vfs.models import Change, Edge, EdgeChange, Entry, EntryRow, GrepHit
from vfs.offload import MEASURE_OFFLOAD_ITEMS, call_offloaded, offload_pool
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
    from vfs.authority import Authority
    from vfs.call_ids import SessionLabel
    from vfs.ops import AuthoredProvenance, ByteRange, CaseMode, GrepOutputMode
    from vfs.paths import ObjectKind
    from vfs.storage.grants import GrantLevel, Posture
    from vfs.storage.replace import EditOperation
    from vfs.vid import Vid

A = TypeVar("A", bound=Outcome)
J = TypeVar("J")


class _Join(NamedTuple, Generic[J]):
    """A batch handed to a verb: joined already, or with the *work* that joins it on the offload pool."""

    batch: J
    work: Callable[[], J] | None = None


_log: Final = logging.getLogger(__name__)
_UNPICKLABLE_DETAIL: Final = "a tool context cannot be pickled; it belongs to one running call"
_LOOP_THREAD_DETAIL: Final = "called on the kernel's loop thread; an async tool declares AsyncToolContext"
_ENDED_DETAIL: Final = "the tool's call has ended; a change in flight may have landed"


# ---------------------------------------------------------------------------
# Public tool contexts and call lifecycle
# ---------------------------------------------------------------------------


class VerbHost(Protocol):
    """Structural protocol for the kernel verb methods forwarded by a tool context."""

    async def read(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: AbstractSet[str] | Sequence[str] | None = None,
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
        columns: AbstractSet[str] | Sequence[str] | None = None,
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
        columns: AbstractSet[str] | Sequence[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]: ...

    async def tree(
        self,
        path: str,
        max_depth: int | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: AbstractSet[str] | Sequence[str] | None = None,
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
        columns: AbstractSet[str] | Sequence[str] | None = None,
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
        columns: AbstractSet[str] | Sequence[str] | None = None,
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
        columns: AbstractSet[str] | Sequence[str] | None = None,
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
        columns: AbstractSet[str] | Sequence[str] | None = None,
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

    async def _tool_cli(
        self,
        line: str,
        *,
        cwd: str = "/",
        stdin: bytes = b"",
        limits: Mapping[str, int] | None = None,
        env: Mapping[str, str] | None = None,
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
    """Shared per-call state, path-joining verb builders, and cancellation lifecycle for one tool invocation."""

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
        fs: VerbHost,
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
        self._signal_end()

    def end_soon(self) -> None:
        """End the context immediately from any thread and schedule loop-side cancellation of in-flight tasks."""
        self._signal_end()
        with contextlib.suppress(RuntimeError):
            self._loop.call_soon_threadsafe(self.end)

    def _signal_end(self) -> None:
        with self._wait_lock:
            self._ended_signal = True
            waiters = list(self._waiters)
            self._waiters.clear()
        for event in waiters:
            event.set()

    # Single source of truth for path-joining and forwarding across all 29 verbs.

    def _build_read(
        self,
        path: str | None,
        paths: Sequence[str] | None,
        columns: AbstractSet[str] | Sequence[str] | None,
        verify: bool,
        range: ByteRange | tuple[int, int] | list[int] | None,
        version: int | None,
    ) -> Coroutine[Any, Any, Rows[EntryRow]]:
        cwd = str(self._cwd)
        return self._fs.read(
            _join_opt_path(cwd, path),
            _join_path_seq(cwd, paths),
            columns=columns,
            authority=self._authority,
            verify=verify,
            range=range,
            version=version,
        )

    def _build_stat(
        self,
        path: str | None,
        paths: Sequence[str] | None,
        columns: AbstractSet[str] | Sequence[str] | None,
    ) -> Coroutine[Any, Any, Rows[EntryRow]]:
        cwd = str(self._cwd)
        return self._fs.stat(
            _join_opt_path(cwd, path),
            _join_path_seq(cwd, paths),
            columns=columns,
            authority=self._authority,
        )

    def _build_versions(
        self,
        path: str | None,
        paths: Sequence[str] | None,
        after: str | None,
        limit: int | None,
    ) -> Coroutine[Any, Any, Versions]:
        cwd = str(self._cwd)
        return self._fs.versions(
            _join_opt_path(cwd, path),
            _join_path_seq(cwd, paths),
            after=after,
            limit=limit,
            authority=self._authority,
        )

    def _build_ls(
        self,
        path: str | None,
        paths: Sequence[str] | None,
        after: str | None,
        limit: int | None,
        columns: AbstractSet[str] | Sequence[str] | None,
    ) -> Coroutine[Any, Any, Rows[EntryRow]]:
        cwd = str(self._cwd)
        return self._fs.ls(
            _join_opt_path(cwd, path),
            _join_path_seq(cwd, paths),
            after=after,
            limit=limit,
            columns=columns,
            authority=self._authority,
        )

    def _build_tree(
        self,
        path: str,
        max_depth: int | None,
        after: str | None,
        limit: int | None,
        columns: AbstractSet[str] | Sequence[str] | None,
    ) -> Coroutine[Any, Any, Rows[EntryRow]]:
        cwd = str(self._cwd)
        return self._fs.tree(
            _join_path(cwd, path),
            max_depth,
            after=after,
            limit=limit,
            columns=columns,
            authority=self._authority,
        )

    def _build_write(
        self,
        entries: Iterable[Entry] | None,
        path: str | None,
        content: str | None,
        data: bytes | None,
        if_vid: Vid | Literal["absent"] | None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None,
        if_absent: bool,
        append: bool,
        parents: bool,
        executable: bool | None,
        request_key: str | None,
    ) -> Coroutine[Any, Any, Rows[Change]]:
        cwd = str(self._cwd)
        # Joined here, on the caller's thread: the batch's hop may run the verb's lambda on the loop.
        joined_path, joined_vids = _join_opt_path(cwd, path), _join_vid_map(cwd, if_vids)
        return _joined_then(
            _join_entries(cwd, entries),
            lambda joined: self._fs.write(
                joined,
                path=joined_path,
                content=content,
                data=data,
                if_vid=if_vid,
                if_vids=joined_vids,
                if_absent=if_absent,
                append=append,
                parents=parents,
                executable=executable,
                request_key=request_key,
                authority=self._authority,
            ),
        )

    def _build_edit(
        self,
        path: str | None,
        old: str | None,
        new: str | None,
        edits: list[EditOperation] | None,
        paths: Sequence[str] | None,
        replace_all: bool,
        if_vid: Vid | Literal["absent"] | None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None,
        request_key: str | None,
    ) -> Coroutine[Any, Any, Rows[Change]]:
        cwd = str(self._cwd)
        return self._fs.edit(
            _join_opt_path(cwd, path),
            old,
            new,
            edits,
            _join_path_seq(cwd, paths),
            replace_all,
            if_vid=if_vid,
            if_vids=_join_vid_map(cwd, if_vids),
            request_key=request_key,
            authority=self._authority,
        )

    def _build_delete(
        self,
        path: str | None,
        paths: Sequence[str] | None,
        cascade: bool,
        if_vid: Vid | Literal["absent"] | None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None,
        request_key: str | None,
    ) -> Coroutine[Any, Any, Rows[Change]]:
        cwd = str(self._cwd)
        return self._fs.delete(
            _join_opt_path(cwd, path),
            _join_path_seq(cwd, paths),
            cascade=cascade,
            if_vid=if_vid,
            if_vids=_join_vid_map(cwd, if_vids),
            request_key=request_key,
            authority=self._authority,
        )

    def _build_restore(
        self,
        path: str | None,
        paths: Sequence[str] | None,
        to: str | None,
        parents: bool,
        if_vid: Vid | Literal["absent"] | None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None,
        request_key: str | None,
    ) -> Coroutine[Any, Any, Rows[Change]]:
        cwd = str(self._cwd)
        return self._fs.restore(
            _join_opt_path(cwd, path),
            _join_path_seq(cwd, paths),
            to=_join_opt_path(cwd, to),
            parents=parents,
            if_vid=if_vid,
            if_vids=_join_vid_map(cwd, if_vids),
            request_key=request_key,
            authority=self._authority,
        )

    def _build_destroy(self, path: str) -> Coroutine[Any, Any, Rows[Change]]:
        return self._fs.destroy(_join_path(str(self._cwd), path), authority=self._authority)

    def _build_accept_body(self, path: str) -> Coroutine[Any, Any, Rows[Change]]:
        return self._fs.accept_body(_join_path(str(self._cwd), path), authority=self._authority)

    def _build_mkdir(
        self,
        path: str,
        parents: bool,
        exist_ok: bool,
        request_key: str | None,
    ) -> Coroutine[Any, Any, Rows[Change]]:
        return self._fs.mkdir(
            _join_path(str(self._cwd), path),
            parents=parents,
            exist_ok=exist_ok,
            request_key=request_key,
            authority=self._authority,
        )

    def _build_mkedge(
        self,
        edges: Sequence[Edge] | None,
        source: str | None,
        target: str | None,
        edge_type: str | None,
        provenance: AuthoredProvenance,
        request_key: str | None,
    ) -> Coroutine[Any, Any, Rows[EdgeChange]]:
        cwd = str(self._cwd)
        joined_source, joined_target = _join_opt_path(cwd, source), _join_opt_path(cwd, target)
        return _joined_then(
            _join_edges(cwd, edges),
            lambda joined: self._fs.mkedge(
                joined,
                source=joined_source,
                target=joined_target,
                edge_type=edge_type,
                provenance=provenance,
                request_key=request_key,
                authority=self._authority,
            ),
        )

    def _build_rmedge(
        self,
        edges: Sequence[Edge] | None,
        source: str | None,
        target: str | None,
        edge_type: str | None,
        request_key: str | None,
    ) -> Coroutine[Any, Any, Rows[EdgeChange]]:
        cwd = str(self._cwd)
        joined_source, joined_target = _join_opt_path(cwd, source), _join_opt_path(cwd, target)
        return _joined_then(
            _join_edges(cwd, edges),
            lambda joined: self._fs.rmedge(
                joined,
                source=joined_source,
                target=joined_target,
                edge_type=edge_type,
                request_key=request_key,
                authority=self._authority,
            ),
        )

    def _build_move(
        self,
        src: str | None,
        dest: str | None,
        moves: Sequence[TwoPathOperation | tuple[str, str]] | None,
        replace: bool,
        if_vid: Vid | Literal["absent"] | None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None,
        if_dest_vid: Vid | Literal["absent"] | None,
        if_dest_vids: Mapping[str, Vid | Literal["absent"]] | None,
        request_key: str | None,
    ) -> Coroutine[Any, Any, Rows[Change]]:
        cwd = str(self._cwd)
        return self._fs.move(
            _join_opt_path(cwd, src),
            _join_opt_path(cwd, dest),
            _join_pairs(cwd, moves),
            replace=replace,
            if_vid=if_vid,
            if_vids=_join_vid_map(cwd, if_vids),
            if_dest_vid=if_dest_vid,
            if_dest_vids=_join_vid_map(cwd, if_dest_vids),
            request_key=request_key,
            authority=self._authority,
        )

    def _build_copy(
        self,
        src: str | None,
        dest: str | None,
        copies: Sequence[TwoPathOperation | tuple[str, str]] | None,
        replace: bool,
        if_vid: Vid | Literal["absent"] | None,
        if_vids: Mapping[str, Vid | Literal["absent"]] | None,
        if_dest_vid: Vid | Literal["absent"] | None,
        if_dest_vids: Mapping[str, Vid | Literal["absent"]] | None,
        request_key: str | None,
    ) -> Coroutine[Any, Any, Rows[Change]]:
        cwd = str(self._cwd)
        return self._fs.copy(
            _join_opt_path(cwd, src),
            _join_opt_path(cwd, dest),
            _join_pairs(cwd, copies),
            replace=replace,
            if_vid=if_vid,
            if_vids=_join_vid_map(cwd, if_vids),
            if_dest_vid=if_dest_vid,
            if_dest_vids=_join_vid_map(cwd, if_dest_vids),
            request_key=request_key,
            authority=self._authority,
        )

    def _build_chmod(
        self,
        path: str | None,
        paths: Sequence[str] | None,
        executable: bool,
    ) -> Coroutine[Any, Any, Rows[Change]]:
        cwd = str(self._cwd)
        return self._fs.chmod(
            _join_opt_path(cwd, path),
            _join_path_seq(cwd, paths),
            executable=executable,
            authority=self._authority,
        )

    def _build_glob(
        self,
        pattern: str,
        paths: Sequence[str] | None,
        ext: tuple[str, ...],
        ext_not: tuple[str, ...],
        globs_not: tuple[str, ...],
        case_mode: CaseMode,
        kind: ObjectKind | None,
        max_count: int | None,
        after: str | None,
        limit: int | None,
        columns: AbstractSet[str] | Sequence[str] | None,
    ) -> Coroutine[Any, Any, Rows[EntryRow]]:
        cwd = str(self._cwd)
        scoped = (cwd,) if paths is None else _join_path_seq(cwd, paths)
        return self._fs.glob(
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
            authority=self._authority,
        )

    def _build_grep(
        self,
        pattern: str,
        paths: Sequence[str] | None,
        ext: tuple[str, ...],
        ext_not: tuple[str, ...],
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
        columns: AbstractSet[str] | Sequence[str] | None,
    ) -> Coroutine[Any, Any, Rows[GrepHit]]:
        cwd = str(self._cwd)
        scoped = (cwd,) if paths is None else _join_path_seq(cwd, paths)
        return self._fs.grep(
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
            authority=self._authority,
        )

    def _build_search(
        self,
        query: str,
        limit: int,
        paths: Sequence[str] | None,
        ext: tuple[str, ...],
        ext_not: tuple[str, ...],
        globs: tuple[str, ...],
        globs_not: tuple[str, ...],
        columns: AbstractSet[str] | Sequence[str] | None,
    ) -> Coroutine[Any, Any, Ranking]:
        cwd = str(self._cwd)
        scoped = (cwd,) if paths is None else _join_path_seq(cwd, paths)
        return self._fs.search(
            query,
            limit=limit,
            paths=scoped,
            ext=ext,
            ext_not=ext_not,
            globs=globs,
            globs_not=globs_not,
            columns=columns,
            authority=self._authority,
        )

    def _build_traverse(
        self,
        method: str,
        path: str | None,
        paths: Sequence[str] | None,
        depth: int | None,
        edge_types: tuple[str, ...],
        edge_types_not: tuple[str, ...],
        minimal: bool,
        limit: int | None,
        columns: AbstractSet[str] | Sequence[str] | None,
    ) -> Coroutine[Any, Any, Graph]:
        cwd = str(self._cwd)
        return self._fs.traverse(
            method,
            _join_opt_path(cwd, path),
            _join_path_seq(cwd, paths),
            depth=depth,
            edge_types=edge_types,
            edge_types_not=edge_types_not,
            minimal=minimal,
            limit=limit,
            columns=columns,
            authority=self._authority,
        )

    def _build_cli(
        self,
        line: str,
        cwd: str,
        stdin: bytes,
        limits: Mapping[str, int] | None,
    ) -> Coroutine[Any, Any, Run]:
        joined_cwd = _join_path(str(self._cwd), cwd)
        if self._env:
            return self._fs._tool_cli(
                line, cwd=joined_cwd, stdin=stdin, limits=limits, env=self._env, authority=self._authority
            )
        return self._fs.cli(line, cwd=joined_cwd, stdin=stdin, limits=limits, authority=self._authority)

    def _build_exec(
        self,
        path: str,
        args: tuple[str, ...] | list[str],
        arguments: dict[str, Any] | None,
        stdin: bytes | None,
        cwd: str,
        env: Mapping[str, str] | None,
    ) -> Coroutine[Any, Any, Run]:
        base_cwd = str(self._cwd)
        return self._fs.exec(
            _join_path(base_cwd, path),
            args,
            arguments=arguments,
            stdin=stdin,
            cwd=_join_path(base_cwd, cwd),
            env=env,
            authority=self._authority,
        )

    def _build_grant(
        self,
        path: str,
        principal: str,
        level: GrantLevel,
        request_key: str | None,
    ) -> Coroutine[Any, Any, Grants]:
        return self._fs.grant(
            _join_path(str(self._cwd), path),
            principal,
            level,
            request_key=request_key,
            authority=self._authority,
        )

    def _build_revoke(
        self,
        path: str,
        principal: str,
        request_key: str | None,
    ) -> Coroutine[Any, Any, Grants]:
        return self._fs.revoke(
            _join_path(str(self._cwd), path),
            principal,
            request_key=request_key,
            authority=self._authority,
        )

    def _build_grants(self, path: str) -> Coroutine[Any, Any, Grants]:
        return self._fs.grants(_join_path(str(self._cwd), path), authority=self._authority)

    def _build_set_posture(self, path: str, posture: Posture) -> Coroutine[Any, Any, Grants]:
        return self._fs.set_posture(_join_path(str(self._cwd), path), posture, authority=self._authority)

    def _build_add_member(self, group: str, member: str, path: str) -> Coroutine[Any, Any, Grants]:
        return self._fs.add_member(group, member, path=_join_path(str(self._cwd), path), authority=self._authority)

    def _build_remove_member(self, group: str, member: str, path: str) -> Coroutine[Any, Any, Grants]:
        return self._fs.remove_member(group, member, path=_join_path(str(self._cwd), path), authority=self._authority)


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

    Verbs (29, matching the file system less ``authority``, with relative path
    strings resolved against ``cwd`` and ``glob``/``grep``/``search`` defaulting
    to ``cwd``; the relative path of an ``Entry`` or an end of an ``Edge`` is
    joined to ``cwd`` as a string is, and a ``Path`` value is absolute):
    ``read``, ``stat``, ``versions``, ``ls``, ``tree``, ``write``,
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
        """The :class:`SessionLabel` of the enclosing session call, or ``None`` outside a session."""
        return self._state._session

    def __reduce__(self) -> NoReturn:
        raise TypeError(_UNPICKLABLE_DETAIL)

    async def read(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: AbstractSet[str] | Sequence[str] | None = None,
        verify: bool = True,
        range: ByteRange | tuple[int, int] | list[int] | None = None,
        version: int | None = None,
    ) -> Rows[EntryRow]:
        return await _run_async(
            self._state,
            "read",
            Rows[EntryRow],
            lambda: self._state._build_read(path, paths, columns, verify, range, version),
        )

    async def stat(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[EntryRow]:
        return await _run_async(
            self._state,
            "stat",
            Rows[EntryRow],
            lambda: self._state._build_stat(path, paths, columns),
        )

    async def versions(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
    ) -> Versions:
        return await _run_async(
            self._state,
            "versions",
            Versions,
            lambda: self._state._build_versions(path, paths, after, limit),
        )

    async def ls(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[EntryRow]:
        return await _run_async(
            self._state,
            "ls",
            Rows[EntryRow],
            lambda: self._state._build_ls(path, paths, after, limit, columns),
        )

    async def tree(
        self,
        path: str,
        max_depth: int | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[EntryRow]:
        return await _run_async(
            self._state,
            "tree",
            Rows[EntryRow],
            lambda: self._state._build_tree(path, max_depth, after, limit, columns),
        )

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
        return await _run_async(
            self._state,
            "write",
            Rows[Change],
            lambda: self._state._build_write(
                entries, path, content, data, if_vid, if_vids, if_absent, append, parents, executable, request_key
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
        return await _run_async(
            self._state,
            "edit",
            Rows[Change],
            lambda: self._state._build_edit(path, old, new, edits, paths, replace_all, if_vid, if_vids, request_key),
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
        return await _run_async(
            self._state,
            "delete",
            Rows[Change],
            lambda: self._state._build_delete(path, paths, cascade, if_vid, if_vids, request_key),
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
        return await _run_async(
            self._state,
            "restore",
            Rows[Change],
            lambda: self._state._build_restore(path, paths, to, parents, if_vid, if_vids, request_key),
        )

    async def destroy(self, path: str = "/trash") -> Rows[Change]:
        return await _run_async(self._state, "destroy", Rows[Change], lambda: self._state._build_destroy(path))

    async def accept_body(self, path: str) -> Rows[Change]:
        return await _run_async(self._state, "accept_body", Rows[Change], lambda: self._state._build_accept_body(path))

    async def mkdir(
        self,
        path: str,
        *,
        parents: bool = False,
        exist_ok: bool = False,
        request_key: str | None = None,
    ) -> Rows[Change]:
        return await _run_async(
            self._state,
            "mkdir",
            Rows[Change],
            lambda: self._state._build_mkdir(path, parents, exist_ok, request_key),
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
        return await _run_async(
            self._state,
            "mkedge",
            Rows[EdgeChange],
            lambda: self._state._build_mkedge(edges, source, target, edge_type, provenance, request_key),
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
        return await _run_async(
            self._state,
            "rmedge",
            Rows[EdgeChange],
            lambda: self._state._build_rmedge(edges, source, target, edge_type, request_key),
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
        return await _run_async(
            self._state,
            "move",
            Rows[Change],
            lambda: self._state._build_move(
                src, dest, moves, replace, if_vid, if_vids, if_dest_vid, if_dest_vids, request_key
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
        return await _run_async(
            self._state,
            "copy",
            Rows[Change],
            lambda: self._state._build_copy(
                src, dest, copies, replace, if_vid, if_vids, if_dest_vid, if_dest_vids, request_key
            ),
        )

    async def chmod(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        executable: bool,
    ) -> Rows[Change]:
        return await _run_async(
            self._state,
            "chmod",
            Rows[Change],
            lambda: self._state._build_chmod(path, paths, executable),
        )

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
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[EntryRow]:
        return await _run_async(
            self._state,
            "glob",
            Rows[EntryRow],
            lambda: self._state._build_glob(
                pattern, paths, ext, ext_not, globs_not, case_mode, kind, max_count, after, limit, columns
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
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[GrepHit]:
        return await _run_async(
            self._state,
            "grep",
            Rows[GrepHit],
            lambda: self._state._build_grep(
                pattern,
                paths,
                ext,
                ext_not,
                globs,
                globs_not,
                case_mode,
                fixed_strings,
                word_regexp,
                invert_match,
                before_context,
                after_context,
                output_mode,
                max_count,
                allow_scan,
                columns,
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
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Ranking:
        return await _run_async(
            self._state,
            "search",
            Ranking,
            lambda: self._state._build_search(query, limit, paths, ext, ext_not, globs, globs_not, columns),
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
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Graph:
        return await _run_async(
            self._state,
            "traverse",
            Graph,
            lambda: self._state._build_traverse(
                method, path, paths, depth, edge_types, edge_types_not, minimal, limit, columns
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
        return await _run_async(
            self._state,
            "cli",
            Run,
            lambda: self._state._build_cli(line, cwd, stdin, limits),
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
        return await _run_async(
            self._state,
            "exec",
            Run,
            lambda: self._state._build_exec(path, args, arguments, stdin, cwd, env),
        )

    async def grant(
        self,
        path: str,
        principal: str,
        level: GrantLevel,
        *,
        request_key: str | None = None,
    ) -> Grants:
        return await _run_async(
            self._state,
            "grant",
            Grants,
            lambda: self._state._build_grant(path, principal, level, request_key),
        )

    async def revoke(
        self,
        path: str,
        principal: str,
        *,
        request_key: str | None = None,
    ) -> Grants:
        return await _run_async(
            self._state,
            "revoke",
            Grants,
            lambda: self._state._build_revoke(path, principal, request_key),
        )

    async def grants(self, path: str) -> Grants:
        return await _run_async(self._state, "grants", Grants, lambda: self._state._build_grants(path))

    async def set_posture(self, path: str, posture: Posture) -> Grants:
        return await _run_async(
            self._state, "set_posture", Grants, lambda: self._state._build_set_posture(path, posture)
        )

    async def add_member(self, group: str, member: str, *, path: str = "/") -> Grants:
        return await _run_async(
            self._state, "add_member", Grants, lambda: self._state._build_add_member(group, member, path)
        )

    async def remove_member(self, group: str, member: str, *, path: str = "/") -> Grants:
        return await _run_async(
            self._state, "remove_member", Grants, lambda: self._state._build_remove_member(group, member, path)
        )


class ToolContext:
    """Blocking :term:`context` handed to a plain ``def`` :term:`tool` for one call.

    Declare one parameter typed ``ToolContext`` (at any position and under any
    name, optionally inside ``Annotated``) to read, search, and modify files as
    the caller who ran the tool. The context parameter is excluded from the
    tool's schema, manual, and options.

    Read-only call facts: ``authority`` (the caller's :class:`Authority`),
    ``cwd`` (the call's working directory :class:`Path`), ``env`` (an immutable
    mapping of environment variables), and ``session`` (the
    :class:`SessionLabel` bound when called through a :term:`session`, or
    ``None``).

    Verbs (29, matching the file system less ``authority``, with relative path
    strings resolved against ``cwd`` and ``glob``/``grep``/``search`` defaulting
    to ``cwd``; the relative path of an ``Entry`` or an end of an ``Edge`` is
    joined to ``cwd`` as a string is, and a ``Path`` value is absolute):
    ``read``, ``stat``, ``versions``, ``ls``, ``tree``, ``write``,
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
        """The :class:`SessionLabel` of the enclosing session call, or ``None`` outside a session."""
        return self._state._session

    def __reduce__(self) -> NoReturn:
        raise TypeError(_UNPICKLABLE_DETAIL)

    def read(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: AbstractSet[str] | Sequence[str] | None = None,
        verify: bool = True,
        range: ByteRange | tuple[int, int] | list[int] | None = None,
        version: int | None = None,
    ) -> Rows[EntryRow]:
        return _run_sync(
            self._state,
            "read",
            Rows[EntryRow],
            lambda: self._state._build_read(path, paths, columns, verify, range, version),
        )

    def stat(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[EntryRow]:
        return _run_sync(
            self._state,
            "stat",
            Rows[EntryRow],
            lambda: self._state._build_stat(path, paths, columns),
        )

    def versions(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
    ) -> Versions:
        return _run_sync(
            self._state,
            "versions",
            Versions,
            lambda: self._state._build_versions(path, paths, after, limit),
        )

    def ls(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[EntryRow]:
        return _run_sync(
            self._state,
            "ls",
            Rows[EntryRow],
            lambda: self._state._build_ls(path, paths, after, limit, columns),
        )

    def tree(
        self,
        path: str,
        max_depth: int | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[EntryRow]:
        return _run_sync(
            self._state,
            "tree",
            Rows[EntryRow],
            lambda: self._state._build_tree(path, max_depth, after, limit, columns),
        )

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
        return _run_sync(
            self._state,
            "write",
            Rows[Change],
            lambda: self._state._build_write(
                entries, path, content, data, if_vid, if_vids, if_absent, append, parents, executable, request_key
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
        return _run_sync(
            self._state,
            "edit",
            Rows[Change],
            lambda: self._state._build_edit(path, old, new, edits, paths, replace_all, if_vid, if_vids, request_key),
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
        return _run_sync(
            self._state,
            "delete",
            Rows[Change],
            lambda: self._state._build_delete(path, paths, cascade, if_vid, if_vids, request_key),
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
        return _run_sync(
            self._state,
            "restore",
            Rows[Change],
            lambda: self._state._build_restore(path, paths, to, parents, if_vid, if_vids, request_key),
        )

    def destroy(self, path: str = "/trash") -> Rows[Change]:
        return _run_sync(self._state, "destroy", Rows[Change], lambda: self._state._build_destroy(path))

    def accept_body(self, path: str) -> Rows[Change]:
        return _run_sync(self._state, "accept_body", Rows[Change], lambda: self._state._build_accept_body(path))

    def mkdir(
        self,
        path: str,
        *,
        parents: bool = False,
        exist_ok: bool = False,
        request_key: str | None = None,
    ) -> Rows[Change]:
        return _run_sync(
            self._state,
            "mkdir",
            Rows[Change],
            lambda: self._state._build_mkdir(path, parents, exist_ok, request_key),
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
        return _run_sync(
            self._state,
            "mkedge",
            Rows[EdgeChange],
            lambda: self._state._build_mkedge(edges, source, target, edge_type, provenance, request_key),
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
        return _run_sync(
            self._state,
            "rmedge",
            Rows[EdgeChange],
            lambda: self._state._build_rmedge(edges, source, target, edge_type, request_key),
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
        return _run_sync(
            self._state,
            "move",
            Rows[Change],
            lambda: self._state._build_move(
                src, dest, moves, replace, if_vid, if_vids, if_dest_vid, if_dest_vids, request_key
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
        return _run_sync(
            self._state,
            "copy",
            Rows[Change],
            lambda: self._state._build_copy(
                src, dest, copies, replace, if_vid, if_vids, if_dest_vid, if_dest_vids, request_key
            ),
        )

    def chmod(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        executable: bool,
    ) -> Rows[Change]:
        return _run_sync(
            self._state,
            "chmod",
            Rows[Change],
            lambda: self._state._build_chmod(path, paths, executable),
        )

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
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[EntryRow]:
        return _run_sync(
            self._state,
            "glob",
            Rows[EntryRow],
            lambda: self._state._build_glob(
                pattern, paths, ext, ext_not, globs_not, case_mode, kind, max_count, after, limit, columns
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
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[GrepHit]:
        return _run_sync(
            self._state,
            "grep",
            Rows[GrepHit],
            lambda: self._state._build_grep(
                pattern,
                paths,
                ext,
                ext_not,
                globs,
                globs_not,
                case_mode,
                fixed_strings,
                word_regexp,
                invert_match,
                before_context,
                after_context,
                output_mode,
                max_count,
                allow_scan,
                columns,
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
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Ranking:
        return _run_sync(
            self._state,
            "search",
            Ranking,
            lambda: self._state._build_search(query, limit, paths, ext, ext_not, globs, globs_not, columns),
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
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Graph:
        return _run_sync(
            self._state,
            "traverse",
            Graph,
            lambda: self._state._build_traverse(
                method, path, paths, depth, edge_types, edge_types_not, minimal, limit, columns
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
        return _run_sync(
            self._state,
            "cli",
            Run,
            lambda: self._state._build_cli(line, cwd, stdin, limits),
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
        return _run_sync(
            self._state,
            "exec",
            Run,
            lambda: self._state._build_exec(path, args, arguments, stdin, cwd, env),
        )

    def grant(
        self,
        path: str,
        principal: str,
        level: GrantLevel,
        *,
        request_key: str | None = None,
    ) -> Grants:
        return _run_sync(
            self._state,
            "grant",
            Grants,
            lambda: self._state._build_grant(path, principal, level, request_key),
        )

    def revoke(
        self,
        path: str,
        principal: str,
        *,
        request_key: str | None = None,
    ) -> Grants:
        return _run_sync(
            self._state,
            "revoke",
            Grants,
            lambda: self._state._build_revoke(path, principal, request_key),
        )

    def grants(self, path: str) -> Grants:
        return _run_sync(self._state, "grants", Grants, lambda: self._state._build_grants(path))

    def set_posture(self, path: str, posture: Posture) -> Grants:
        return _run_sync(self._state, "set_posture", Grants, lambda: self._state._build_set_posture(path, posture))

    def add_member(self, group: str, member: str, *, path: str = "/") -> Grants:
        return _run_sync(self._state, "add_member", Grants, lambda: self._state._build_add_member(group, member, path))

    def remove_member(self, group: str, member: str, *, path: str = "/") -> Grants:
        return _run_sync(
            self._state, "remove_member", Grants, lambda: self._state._build_remove_member(group, member, path)
        )


@overload
def build_tool_context(
    *,
    fs: VerbHost,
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
    fs: VerbHost,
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
    fs: VerbHost,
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
    fs: VerbHost,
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
    """Build a properly typed refusal answer for *op* with *kind* and *detail*."""
    raw = refused(op, classified(kind, detail=detail), answer=answer_type)
    if answer_type is Run:
        return as_answer(run_of(raw), answer_type)
    return raw


async def _run_async(
    state: ToolContextLifecycle,
    op: str,
    answer_type: type[A],
    coro_factory: Callable[[], Coroutine[Any, Any, A]],
) -> A:
    """Run one nested verb on the kernel loop for ``AsyncToolContext``, tracking it for end-of-call cancellation."""
    if state._ended:
        return _refusal_answer(op, answer_type, ErrorKind.cancelled, _ENDED_DETAIL)
    if asyncio.get_running_loop() is not state._loop:
        msg = "AsyncToolContext verb awaited on a different event loop than the kernel's"
        raise RuntimeError(msg)
    task = state._loop.create_task(coro_factory(), context=state._call_context.copy())
    state._in_flight.add(task)
    try:
        return await task
    finally:
        state._in_flight.discard(task)
        if not task.done():
            task.cancel()


def _run_sync(
    state: ToolContextLifecycle,
    op: str,
    answer_type: type[A],
    coro_factory: Callable[[], Coroutine[Any, Any, A]],
) -> A:
    """Submit one nested verb from a plain tool thread onto the kernel loop and wait until it finishes or ends."""
    if state._ended_signal:
        return _refusal_answer(op, answer_type, ErrorKind.cancelled, _ENDED_DETAIL)
    if threading.get_ident() == state._loop_thread_id:
        return _refusal_answer(op, answer_type, ErrorKind.invalid, _LOOP_THREAD_DETAIL)

    # Evaluate path-joining and user iterables on the calling worker thread, never on the kernel loop thread.
    coro = coro_factory()
    done = threading.Event()
    box: list[tuple[bool, Any]] = []
    with state._wait_lock:
        if state._ended_signal:
            coro.close()
            return _refusal_answer(op, answer_type, ErrorKind.cancelled, _ENDED_DETAIL)
        state._waiters.add(done)

    def _start_on_loop() -> None:
        if state._ended:
            coro.close()
            return
        try:
            task = state._loop.create_task(coro, context=state._call_context.copy())
        except BaseException as exc:
            coro.close()
            if not done.is_set():
                box.append((False, exc))
                done.set()
            return
        state._in_flight.add(task)

        def _on_done(finished: asyncio.Task[A]) -> None:
            state._in_flight.discard(finished)
            if done.is_set():
                if not finished.cancelled() and (late_exc := finished.exception()) is not None:
                    _log.debug("nested tool call %s raised %s after context ended", op, type(late_exc).__name__)
                return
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
            coro.close()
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
    """Join a relative path string (including empty string) against *cwd*; leave absolute or non-string untouched."""
    if not isinstance(raw, str) or raw.startswith("/"):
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
    if all(not isinstance(item, str) or item.startswith("/") for item in raw):
        return raw
    return [_join_path(cwd, item) for item in raw]


def _join_entries(cwd: str, entries: Iterable[Entry] | None) -> _Join[Iterable[Entry] | None]:
    """Join relative ``Entry`` paths against *cwd* without copying a batch that holds none.

    A relative spelling is the one an entry kept at construction, while it still names the path the
    entry holds, or the plain relative string a ``model_construct`` entry holds. A batch of
    ``MEASURE_OFFLOAD_ITEMS`` or more that holds one is joined later, in one hop to the offload pool.
    """
    if entries is None or isinstance(entries, (str, bytes)) or not isinstance(entries, Iterable):
        return _Join(entries)
    batch = entries if isinstance(entries, Sequence) else list(entries)
    if not any(isinstance(item, Entry) and _may_be_relative_entry(item) for item in batch):
        return _Join(batch)
    return _join_batch(batch, lambda item: _joined_entry(cwd, item))


def _join_edges(cwd: str, edges: Sequence[Edge] | None) -> _Join[Sequence[Edge] | None]:
    """Join relative ``Edge`` ends against *cwd*, each on its own, without copying a batch that holds none.

    An end is relative as an entry's path is (see :func:`_join_entries`), and a batch is joined in
    one hop to the offload pool at the same size. The verb takes any iterable, so one that is no
    sequence is read here, once, and handed on as the list it held.
    """
    if edges is None or isinstance(edges, (str, bytes)) or not isinstance(edges, Iterable):
        return _Join(edges)
    batch = edges if isinstance(edges, Sequence) else list(edges)
    if not any(isinstance(item, Edge) and _may_be_relative_edge(item) for item in batch):
        return _Join(batch)
    return _join_batch(batch, lambda item: _joined_edge(cwd, item))


def _join_batch(batch: Sequence[Any], join_one: Callable[[Any], Any]) -> _Join[Any]:
    """*join_one* over *batch* now, on the calling thread, or as one hop's work at ``MEASURE_OFFLOAD_ITEMS``."""
    if len(batch) < MEASURE_OFFLOAD_ITEMS:
        return _Join([join_one(item) for item in batch])
    return _Join(batch, lambda: [join_one(item) for item in batch])


def _joined_then(join: _Join[J], verb: Callable[[J], Coroutine[Any, Any, A]]) -> Coroutine[Any, Any, A]:
    """*verb* of the joined batch: called now when it is joined, else after the join's hop to the pool."""
    if join.work is None:
        return verb(join.batch)
    return _verb_after_hop(join.work, verb)


async def _verb_after_hop(work: Callable[[], J], verb: Callable[[J], Coroutine[Any, Any, A]]) -> A:
    """Join on the offload pool, so the loop never holds a large batch's join, then run *verb*."""
    return await verb(await call_offloaded(offload_pool(), work))


def _may_be_relative_entry(entry: Entry) -> bool:
    """Whether *entry* kept a relative spelling or holds a relative ``model_construct`` path: one read each."""
    return entry._relative_path is not None or _constructed_relative(entry.path)


def _may_be_relative_edge(edge: Edge) -> bool:
    """Whether either end of *edge* kept a relative spelling or holds a relative ``model_construct`` string."""
    return (
        edge._relative_source is not None
        or edge._relative_target is not None
        or _constructed_relative(edge.source)
        or _constructed_relative(edge.target)
    )


def _constructed_relative(held: object) -> bool:
    """Whether *held* is a relative string, which only a ``model_construct`` model can hold."""
    return isinstance(held, str) and not held.startswith("/")


def _spelling_to_join(held: object, kept: str | None) -> str | None:
    """The spelling of one path to join: a relative string held, else *kept* while it still names *held*.

    A kept spelling whose resolution from ``/`` is no longer the path held was replaced after the model
    was built (``model_copy``, a mount rebase, an assignment), and the model is taken as absolute.
    """
    if _constructed_relative(held):
        assert isinstance(held, str)
        return held
    if kept is None or resolve_path(kept).path != held:
        return None
    return kept


def _joined_entry(cwd: str, item: Any) -> Any:
    """*item* joined against *cwd*: ``path``, ``name`` and ``ext`` from the place it lands; ``kind`` as built."""
    if not isinstance(item, Entry):
        return item
    spelling = _spelling_to_join(item.path, item._relative_path)
    if spelling is None:
        return item
    joined = absolute_from_cwd(cwd, spelling)
    resolved = resolve_path(joined).path
    if resolved is None:
        copy = item.model_copy(update={"path": joined})
    else:
        copy = item.model_copy(update={"path": resolved, "name": resolved.name, "ext": resolved.ext})
    copy._relative_path = None
    return copy


def _joined_edge(cwd: str, item: Any) -> Any:
    """*item* with each relative end joined against *cwd* on its own, branded where valid."""
    if not isinstance(item, Edge):
        return item
    source = _spelling_to_join(item.source, item._relative_source)
    target = _spelling_to_join(item.target, item._relative_target)
    if source is None and target is None:
        return item
    update = {
        "source": item.source if source is None else _join_and_brand(cwd, source),
        "target": item.target if target is None else _join_and_brand(cwd, target),
    }
    copy = item.model_copy(update=update)
    copy._relative_source = None
    copy._relative_target = None
    return copy


def _join_and_brand(cwd: str, spelling: str) -> Path | str:
    """Join a relative *spelling* and brand it to :class:`Path` when valid; leave invalid strings for the gate."""
    joined = absolute_from_cwd(cwd, spelling)
    resolved = resolve_path(joined)
    return resolved.path if resolved.path is not None else joined


def _join_pairs(
    cwd: str,
    pairs: Sequence[TwoPathOperation | tuple[str, str]] | None,
) -> Sequence[TwoPathOperation | tuple[str, str]] | None:
    """Join relative ``(src, dest)`` pairs against *cwd* in one pass without copying all-absolute sequences.

    A pair is each shape the verb takes for one: a ``TwoPathOperation``, or a tuple or a list of two.
    The verb takes any iterable of them, so one that is no sequence is read here, once, and handed on
    as the list it held.
    """
    if pairs is None or isinstance(pairs, (str, bytes)) or not isinstance(pairs, Iterable):
        return pairs
    batch: Sequence[Any] = pairs if isinstance(pairs, Sequence) else list(pairs)
    if not any(_is_relative_pair(item) for item in batch):
        return batch
    return [_joined_pair(cwd, item) if _is_relative_pair(item) else item for item in batch]


def _is_relative_pair(item: object) -> bool:
    """Whether *item* has the shape of a pair and a relative end."""
    if not isinstance(item, (tuple, list)) or len(item) != 2:
        return False
    return any(isinstance(end, str) and not end.startswith("/") for end in item)


def _joined_pair(cwd: str, item: Sequence[str]) -> TwoPathOperation | tuple[str, str]:
    """The pair *item* with each end joined against *cwd*, a ``TwoPathOperation`` where it was one."""
    src, dest = (_join_path(cwd, end) for end in item)
    return TwoPathOperation(src, dest) if isinstance(item, TwoPathOperation) else (src, dest)


def _join_vid_map(
    cwd: str,
    vids: Mapping[str, Vid | Literal["absent"]] | None,
) -> Mapping[str, Vid | Literal["absent"]] | None:
    """Join relative keys of ``if_vids`` / ``if_dest_vids`` against *cwd* while preserving duplicate-key conflicts."""
    if vids is None or not isinstance(vids, Mapping):
        return vids
    if all(not isinstance(key, str) or key.startswith("/") for key in vids):
        return vids
    out: dict[str, Vid | Literal["absent"]] = {}
    for key, val in vids.items():
        if isinstance(key, str):
            target = key if key.startswith("/") else absolute_from_cwd(cwd, key)
            while target in out:
                target = "/" + target
            out[target] = val
        else:
            out[key] = val
    return out
