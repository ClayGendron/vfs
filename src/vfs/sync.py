"""The synchronous face of the kernel and its session, for callers without a loop.

``VirtualFileSystem`` owns one asyncio loop on one daemon thread and
forwards every verb of :class:`~vfs.base.AsyncVirtualFileSystem` through it,
so a notebook cell, a plain script or a pipeline worker calls a verb and
gets its answer back with no ``asyncio.run`` and no running-loop
error. ``Session`` does the same for :class:`~vfs.session.AsyncSession`.

    from vfs import VirtualFileSystem
    from vfs.storage.backends.memory import InMemoryStorage

    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        fs.write(path="/a.txt", content="x")
        result = fs.read("/a.txt")

Every twin has the original's exact parameters and returns what the
original returns; a management method's exception is raised unchanged.
The facade's loop is the only loop its storage ever sees, which is what
makes an asyncpg engine safe inside a notebook whose own loop is running.
A verb called on a thread whose own event loop is running blocks that
loop until it returns; the first such call on a facade says so once, as
a ``RuntimeWarning`` pointed at the caller's line, and is served.
"""

from __future__ import annotations

import asyncio
import functools
import sys
import threading
import warnings
from typing import TYPE_CHECKING, Any, Final, Literal, TypeVar

from vfs.base import AsyncVirtualFileSystem
from vfs.call_log import LOG_LIFETIME
from vfs.models import Change, EdgeChange, EntryRow, GrepHit
from vfs.mounts import Kernel
from vfs.offload import TOOL_WORKERS
from vfs.ops import TRAVERSE_DEPTH_DEFAULT, TRAVERSE_LIMIT_DEFAULT
from vfs.rerank import BM25Rerank
from vfs.results import ErrorKind, Grants, Graph, Outcome, Ranking, Rows, Versions, classified, refused
from vfs.results.execution import run_of
from vfs.session_records import SESSION_LIFETIME
from vfs.shell import refused_line
from vfs.sync_session import Session

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine, Iterable, Mapping, Sequence
    from collections.abc import Set as AbstractSet
    from concurrent.futures import Future
    from datetime import timedelta
    from os import PathLike
    from types import TracebackType

    from vfs.authority import Authority
    from vfs.credentials import Credential, CredentialStore
    from vfs.decisions import Policy
    from vfs.embedding.provider import EmbeddingProvider
    from vfs.models import Edge, Entry
    from vfs.mounts import EdgeLocation, Location, Mount, OpenMount
    from vfs.ops import AuthoredProvenance, ByteRange, CaseMode, GrepOutputMode, Op, TwoPathOperation
    from vfs.paths import ObjectKind
    from vfs.permissions import Permission, PermissionMap
    from vfs.rerank import Reranker
    from vfs.results import A, Run
    from vfs.session_records import SessionPage
    from vfs.storage import StorageBackend
    from vfs.storage.grants import GrantLevel, Posture
    from vfs.storage.replace import EditOperation
    from vfs.tools import Tool
    from vfs.vid import Vid

# What a coroutine run on the loop answers with, which the hop that waits for it returns.
T = TypeVar("T")

# The modules of the synchronous face, whose frames a warning steps past to reach its caller.
_FACADE_MODULES: Final = frozenset({__name__, Session.__module__})


LOOP_THREAD_NAME: Final = "vfs-sync-loop"
"""The name of every facade's loop thread, so a leak shows in ``threading.enumerate()``."""

LOOP_THREAD_DETAIL: Final = (
    "called from the facade's own loop thread; a callback running on the loop uses AsyncVirtualFileSystem"
)
"""The deadlock refusal: a call that would block the loop on a future the same loop must finish."""

CLOSED_DETAIL: Final = "the filesystem is closed"
"""The closed refusal, the same words the router mints after its own close."""

CLOSED_MANAGEMENT_DETAIL: Final = "the filesystem is closed; the loop thread has stopped"
"""The closed refusal for a management method, which raises by contract."""

FOREIGN_LOOP_WARNING: Final = (
    "VirtualFileSystem.{op} called on a thread whose event loop is running; the call blocks that loop until"
    " it returns. In a notebook cell that is expected and this is the one notice; inside async code use"
    " AsyncVirtualFileSystem."
)
"""The once-per-facade notice: the one mistake no type checker sees, named at the caller's line."""


# ---------------------------------------------------------------------------
# The filesystem twin
# ---------------------------------------------------------------------------


class VirtualFileSystem(Kernel):
    """One kernel, one loop, one thread: the kernel's verbs as plain calls.

    Construct it with the router's own parameters, or :meth:`wrap` a router
    already built. Open it with ``with`` or call :meth:`close` yourself;
    closed is final, and closing stops the thread. Each call runs its task
    in a copy of the caller's context taken at submit time, so a context
    variable the caller set is visible to the verb, and the hop budget is
    per task and starts fresh for every call, as for a top-level ``await``.
    A verb called from the facade's own loop thread is refused with an
    ``invalid`` row rather than waited on, because that wait never ends.
    A verb called on a thread whose own loop is running is served and,
    once per facade, warned about, because it blocks that loop meanwhile.
    A verb that takes ``request_key`` is safe to send again where the
    storage keeps answers, as :class:`~vfs.base.AsyncVirtualFileSystem`
    says under "Sending a call twice".

    ``log``, ``log_text``, and ``log_lifetime`` control the call log identically to
    :class:`~vfs.base.AsyncVirtualFileSystem`. Only ``destroy`` of the root's trash removes expired call-log rows, so
    ``log_lifetime`` is a floor. A root in memory keeps its call log in memory, where it grows until ``destroy`` is
    called. Use a root on a database, pass ``log=False``, or set a short ``log_lifetime`` with scheduled ``destroy``
    calls to bound it. ``log_lifetime`` does not change a mount's ``history_days``, so set both together with
    ``set_history_days``.

    ``session_lifetime`` is how long a session lives after its last use, as on
    :class:`~vfs.base.AsyncVirtualFileSystem`: one year by default, ``None`` for no expiry, and a floor that only
    ``destroy`` of the root's trash enforces.

    ``homes`` gives each named caller a home beneath ``/home``, as on :class:`~vfs.base.AsyncVirtualFileSystem`: on
    by default, and off with ``homes=False``.

    ``tool_places`` is how many plain tools, the ones written with ``def``, run at once here, as on
    :class:`~vfs.base.AsyncVirtualFileSystem`: a whole number from 1, and 32 by default.

    ``tool_embedder`` and ``tool_vectors`` say how ``search`` ranks connected MCP servers' tool manuals
    under ``/mcp`` by their vectors, as on :class:`~vfs.base.AsyncVirtualFileSystem`.

    ``python_image`` is the file every run of Python starts from, as on :class:`~vfs.base.AsyncVirtualFileSystem`.
    """

    __slots__ = ("_calls", "_closed", "_fs", "_loop", "_thread", "_warned")

    def __init__(
        self,
        *,
        name: str | None = None,
        title: str | None = None,
        description: str | None = None,
        storage: StorageBackend | None = None,
        permissions: Permission | PermissionMap = "read_write",
        deny_ops: Iterable[Op] = (),
        no_overlay: bool = False,
        hop_budget: int = 16,
        close_timeout: float = 10.0,
        rerankers: Iterable[Reranker] = (BM25Rerank(),),
        default_authority: Authority | None = None,
        policies: Iterable[Policy] = (),
        shell_budgets: Mapping[str, int] | None = None,
        tool_places: int = TOOL_WORKERS,
        log: bool = True,
        log_text: bool = True,
        log_lifetime: timedelta | None = LOG_LIFETIME,
        session_lifetime: timedelta | None = SESSION_LIFETIME,
        homes: bool = True,
        tool_embedder: EmbeddingProvider | None = None,
        tool_vectors: bool = True,
        python_image: str | PathLike[str] | None = None,
    ) -> None:
        # Construction binds nothing to a loop, so it runs here and a refused
        # argument raises the router's own error with no thread left behind.
        router = AsyncVirtualFileSystem(
            name=name,
            title=title,
            description=description,
            storage=storage,
            permissions=permissions,
            deny_ops=deny_ops,
            no_overlay=no_overlay,
            hop_budget=hop_budget,
            close_timeout=close_timeout,
            rerankers=rerankers,
            default_authority=default_authority,
            policies=policies,
            shell_budgets=shell_budgets,
            tool_places=tool_places,
            log=log,
            log_text=log_text,
            log_lifetime=log_lifetime,
            session_lifetime=session_lifetime,
            homes=homes,
            tool_embedder=tool_embedder,
            tool_vectors=tool_vectors,
            python_image=python_image,
        )
        self._attach(router)

    @classmethod
    def wrap(cls, fs: AsyncVirtualFileSystem) -> VirtualFileSystem:
        """The facade over a router the caller already built, and may already have awaited.

        Pinned on SQLite, whose driver tolerates a change of loop. Unproven
        on asyncpg, which binds an engine to the loop that first touched it:
        a router already touched on the notebook's loop is the hazard the
        constructor exists to avoid, so prefer constructing the facade.
        """
        facade = cls.__new__(cls)
        facade._attach(fs)
        return facade

    # -------------------------------------------------------------------
    # lifecycle
    # -------------------------------------------------------------------

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        """Cancel what is in flight, close the router on the loop, stop the loop, join the thread.

        Idempotent and final. The calls this facade launched for other
        threads are cancelled and gathered on the loop before the router
        closes, so the engine never disposes a pool a verb is still drawing
        on; a storage's own background work is left to its own close. The
        loop thread then shuts itself down in its runner, so nothing here
        runs a loop on the caller's thread (which may be running a loop of
        its own).
        """
        self._refuse_loop_thread()
        if self._closed:
            return
        self._closed = True
        try:
            _wait(asyncio.run_coroutine_threadsafe(self._drain_and_close(), self._loop))
        finally:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join()

    def __enter__(self) -> VirtualFileSystem:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    # -------------------------------------------------------------------
    # mount administration
    # -------------------------------------------------------------------

    def add_mount(
        self,
        storage: StorageBackend,
        path: str | None = None,
        *,
        parents: bool = False,
        permissions: Permission | PermissionMap | None = None,
        posture: Posture | None = None,
        deny_ops: Iterable[Op] = (),
        no_overlay: bool = False,
        owned: bool = True,
        authority: Authority | None = None,
    ) -> None:
        return self._await(
            "add_mount",
            self._fs.add_mount,
            storage,
            path,
            parents=parents,
            permissions=permissions,
            posture=posture,
            deny_ops=deny_ops,
            no_overlay=no_overlay,
            owned=owned,
            authority=authority,
        )

    def remove_mount(self, path: str, *, authority: Authority | None = None) -> Mount:
        return self._await("remove_mount", self._fs.remove_mount, path, authority=authority)

    def update_mount(
        self,
        path: str,
        *,
        permissions: Permission | PermissionMap | None = None,
        deny_ops: Iterable[Op] | None = None,
        no_overlay: bool | None = None,
        refresh_caps: bool = False,
        authority: Authority | None = None,
    ) -> None:
        return self._await(
            "update_mount",
            self._fs.update_mount,
            path,
            permissions=permissions,
            deny_ops=deny_ops,
            no_overlay=no_overlay,
            refresh_caps=refresh_caps,
            authority=authority,
        )

    def install_extensions(self, path: str, *, authority: Authority | None = None) -> Outcome:
        """Run the extension install of the storage of the mount at ``path``, as the async method does."""
        return self._await("install_extensions", self._fs.install_extensions, path, authority=authority)

    def mounts(self) -> tuple[Mount, ...]:
        return self._fs.mounts()

    def open_mounts(self) -> tuple[OpenMount, ...]:
        return self._await("open_mounts", self._fs.open_mounts)

    def locate(self, path: str, *, exists: bool = False, authority: Authority | None = None) -> Location:
        return self._await("locate", self._fs.locate, path, exists=exists, authority=authority)

    def locate_edge(
        self, source: str, target: str, *, exists: bool = False, authority: Authority | None = None
    ) -> EdgeLocation:
        return self._await("locate_edge", self._fs.locate_edge, source, target, exists=exists, authority=authority)

    def session(
        self,
        id: str | None = None,
        *,
        authority: Authority | None = None,
        principal: str | None = None,
        audience: Sequence[str] | None = None,
        actor: str | None = None,
        write_guard: bool = True,
    ) -> Session:
        """Find the session named ``id`` for one principal or an audience, or make it, and return its handle.

        It takes the arguments and raises the errors of the kernel's own ``session``, and it reads
        the kernel's records as that call does. Its verbs are the facade's verbs with the identity
        argument filled in. ``write_guard`` is the kernel's: true refuses a change through the
        handle to a file that changed since the session read it.
        """
        asked = {"authority": authority, "principal": principal, "audience": audience, "actor": actor}
        handle = self._await("session", self._fs.session, id, write_guard=write_guard, **asked)
        return Session._of(self, handle)

    def sessions(
        self,
        *,
        owner: str | None = None,
        subject: str | None = None,
        after: str | None = None,
        limit: int | None = None,
        authority: Authority | None = None,
    ) -> SessionPage:
        """List the stored sessions, a page at a time, for the system authority alone; the kernel's ``sessions``."""
        return self._await(
            "sessions", self._fs.sessions, owner=owner, subject=subject, after=after, limit=limit, authority=authority
        )

    def remove_session(self, owner: str, id: str, *, authority: Authority | None = None) -> bool:
        """Remove the session ``id`` of ``owner`` for good, for the system authority alone; the kernel's own call."""
        return self._await("remove_session", self._fs.remove_session, owner, id, authority=authority)

    def capabilities(self) -> frozenset[str]:
        return self._fs.capabilities()

    def add_policy(self, policy: Policy) -> None:
        """Register *policy* on the wrapped kernel without hopping to the loop thread."""
        self._fs.add_policy(policy)

    def remove_policy(self, policy: Policy) -> None:
        """Remove *policy* from the wrapped kernel without hopping to the loop thread."""
        self._fs.remove_policy(policy)

    def policies(self) -> tuple[Policy, ...]:
        """Return the wrapped kernel's registered policies in registration order."""
        return self._fs.policies()

    def add_tool(self, tool: Tool) -> None:
        """Register *tool* on the wrapped kernel without hopping to the loop thread."""
        self._fs.add_tool(tool)

    def remove_tool(self, name: str) -> None:
        """Remove the tool named *name* on the loop thread: its entry goes to the trash, then the catalogue."""
        return self._await("remove_tool", self._fs.remove_tool, name)

    def tools(self) -> tuple[Tool, ...]:
        """Return the wrapped kernel's registered :class:`~vfs.Tool` descriptors in name order."""
        return self._fs.tools()

    def add_mcp(
        self,
        name: str,
        server: str | Sequence[str],
        *,
        list_floor_ms: int | None = None,
        catalogue_bytes: int | None = None,
        resource_bytes: int | None = None,
        in_flight: int | None = None,
        credentials: Credential | CredentialStore | None = None,
        caller_connections: int | None = None,
        embed: bool | None = None,
    ) -> None:
        """Connect an external MCP server under ``/mcp/<name>`` on the wrapped kernel.

        See :meth:`AsyncVirtualFileSystem.add_mcp` for the accepted ``server`` shapes, optional bounds,
        ``credentials``, ``caller_connections`` and ``embed``, and the ``TypeError``, ``ValueError``, ``ImportError``,
        and ``ConnectionError`` exceptions it raises.
        """
        return self._await(
            "add_mcp",
            self._fs.add_mcp,
            name,
            server,
            list_floor_ms=list_floor_ms,
            catalogue_bytes=catalogue_bytes,
            resource_bytes=resource_bytes,
            in_flight=in_flight,
            credentials=credentials,
            caller_connections=caller_connections,
            embed=embed,
        )

    def remove_mcp(self, name: str) -> None:
        """Disconnect the :term:`connected server` named *name* on the wrapped kernel.

        Raises ``TypeError`` for a non-``str`` name, ``ValueError`` when closed or *name* is not
        connected, and ``TimeoutError`` if the connection does not finish closing within ``close_timeout``.
        """
        return self._await("remove_mcp", self._fs.remove_mcp, name)

    def mcp_servers(self) -> tuple[str, ...]:
        """Return the names of connected MCP servers on the wrapped kernel in name order."""
        return self._fs.mcp_servers()

    # -------------------------------------------------------------------
    # reads
    # -------------------------------------------------------------------

    def read(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: AbstractSet[str] | Sequence[str] | None = None,
        authority: Authority | None = None,
        verify: bool = True,
        range: ByteRange | tuple[int, int] | list[int] | None = None,
        version: int | None = None,
    ) -> Rows[EntryRow]:
        return self._result(
            "read",
            Rows[EntryRow],
            self._fs.read,
            path,
            paths,
            columns=columns,
            authority=authority,
            verify=verify,
            range=range,
            version=version,
        )

    def stat(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: AbstractSet[str] | Sequence[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]:
        return self._result("stat", Rows[EntryRow], self._fs.stat, path, paths, columns=columns, authority=authority)

    def versions(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        authority: Authority | None = None,
    ) -> Versions:
        return self._result(
            "versions", Versions, self._fs.versions, path, paths, after=after, limit=limit, authority=authority
        )

    def ls(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: AbstractSet[str] | Sequence[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]:
        return self._result(
            "ls",
            Rows[EntryRow],
            self._fs.ls,
            path,
            paths,
            after=after,
            limit=limit,
            columns=columns,
            authority=authority,
        )

    def tree(
        self,
        path: str,
        max_depth: int | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: AbstractSet[str] | Sequence[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]:
        return self._result(
            "tree",
            Rows[EntryRow],
            self._fs.tree,
            path,
            max_depth,
            after=after,
            limit=limit,
            columns=columns,
            authority=authority,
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
        authority: Authority | None = None,
    ) -> Rows[Change]:
        return self._result(
            "write",
            Rows[Change],
            self._fs.write,
            entries,
            path=path,
            content=content,
            data=data,
            if_vid=if_vid,
            if_vids=if_vids,
            if_absent=if_absent,
            append=append,
            parents=parents,
            executable=executable,
            request_key=request_key,
            authority=authority,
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
        authority: Authority | None = None,
    ) -> Rows[Change]:
        return self._result(
            "edit",
            Rows[Change],
            self._fs.edit,
            path,
            old,
            new,
            edits,
            paths,
            replace_all,
            if_vid=if_vid,
            if_vids=if_vids,
            request_key=request_key,
            authority=authority,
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
        authority: Authority | None = None,
    ) -> Rows[Change]:
        return self._result(
            "delete",
            Rows[Change],
            self._fs.delete,
            path,
            paths,
            cascade=cascade,
            if_vid=if_vid,
            if_vids=if_vids,
            request_key=request_key,
            authority=authority,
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
        authority: Authority | None = None,
    ) -> Rows[Change]:
        return self._result(
            "restore",
            Rows[Change],
            self._fs.restore,
            path,
            paths,
            to=to,
            parents=parents,
            if_vid=if_vid,
            if_vids=if_vids,
            request_key=request_key,
            authority=authority,
        )

    def destroy(self, path: str = "/trash", *, authority: Authority | None = None) -> Rows[Change]:
        return self._result("destroy", Rows[Change], self._fs.destroy, path, authority=authority)

    def accept_body(self, path: str, *, authority: Authority | None = None) -> Rows[Change]:
        return self._result("accept_body", Rows[Change], self._fs.accept_body, path, authority=authority)

    def mkdir(
        self,
        path: str,
        *,
        parents: bool = False,
        exist_ok: bool = False,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        return self._result(
            "mkdir",
            Rows[Change],
            self._fs.mkdir,
            path,
            parents=parents,
            exist_ok=exist_ok,
            request_key=request_key,
            authority=authority,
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
        authority: Authority | None = None,
    ) -> Rows[EdgeChange]:
        return self._result(
            "mkedge",
            Rows[EdgeChange],
            self._fs.mkedge,
            edges,
            source=source,
            target=target,
            edge_type=edge_type,
            provenance=provenance,
            request_key=request_key,
            authority=authority,
        )

    def rmedge(
        self,
        edges: Sequence[Edge] | None = None,
        *,
        source: str | None = None,
        target: str | None = None,
        edge_type: str | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[EdgeChange]:
        return self._result(
            "rmedge",
            Rows[EdgeChange],
            self._fs.rmedge,
            edges,
            source=source,
            target=target,
            edge_type=edge_type,
            request_key=request_key,
            authority=authority,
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
        authority: Authority | None = None,
    ) -> Rows[Change]:
        return self._result(
            "move",
            Rows[Change],
            self._fs.move,
            src,
            dest,
            moves,
            replace=replace,
            if_vid=if_vid,
            if_vids=if_vids,
            if_dest_vid=if_dest_vid,
            if_dest_vids=if_dest_vids,
            request_key=request_key,
            authority=authority,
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
        authority: Authority | None = None,
    ) -> Rows[Change]:
        return self._result(
            "copy",
            Rows[Change],
            self._fs.copy,
            src,
            dest,
            copies,
            replace=replace,
            if_vid=if_vid,
            if_vids=if_vids,
            if_dest_vid=if_dest_vid,
            if_dest_vids=if_dest_vids,
            request_key=request_key,
            authority=authority,
        )

    def chmod(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        executable: bool,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """Set or clear the executable bit of a file, or of each file in ``paths``, blocking until it is done.

        The router's ``chmod``: ``True`` sets the bit and ``False`` clears it; the rung of an edit, or the file's
        owner; one more version when the bit changes and ``unchanged`` when it does not; ``unsupported`` where
        the storage keeps no bit.
        """
        return self._result(
            "chmod", Rows[Change], self._fs.chmod, path, paths, executable=executable, authority=authority
        )

    # -------------------------------------------------------------------
    # find, execution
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
        columns: AbstractSet[str] | Sequence[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]:
        return self._result(
            "glob",
            Rows[EntryRow],
            self._fs.glob,
            pattern,
            paths=paths,
            ext=ext,
            ext_not=ext_not,
            globs_not=globs_not,
            case_mode=case_mode,
            kind=kind,
            max_count=max_count,
            after=after,
            limit=limit,
            columns=columns,
            authority=authority,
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
        authority: Authority | None = None,
    ) -> Rows[GrepHit]:
        return self._result(
            "grep",
            Rows[GrepHit],
            self._fs.grep,
            pattern,
            paths=paths,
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
            authority=authority,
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
        authority: Authority | None = None,
    ) -> Ranking:
        return self._result(
            "search",
            Ranking,
            self._fs.search,
            query,
            limit=limit,
            paths=paths,
            ext=ext,
            ext_not=ext_not,
            globs=globs,
            globs_not=globs_not,
            columns=columns,
            authority=authority,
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
        authority: Authority | None = None,
    ) -> Graph:
        return self._result(
            "traverse",
            Graph,
            self._fs.traverse,
            method,
            path,
            paths,
            depth=depth,
            edge_types=edge_types,
            edge_types_not=edge_types_not,
            minimal=minimal,
            limit=limit,
            columns=columns,
            authority=authority,
        )

    def exec(
        self,
        path: str,
        args: tuple[str, ...] | list[str] = (),
        *,
        arguments: dict[str, Any] | None = None,
        stdin: bytes | None = None,
        cwd: str = "/",
        env: Mapping[str, str] | None = None,
        authority: Authority | None = None,
    ) -> Run:
        """:meth:`AsyncVirtualFileSystem.exec`, synchronous; a tool's words are bound by its schema.

        ``stdin`` is bound to one argument or refused, and this face's own refusals are lifted alike.
        """
        asked = {"arguments": arguments, "stdin": stdin, "cwd": cwd, "env": env, "authority": authority}
        return self._run(self._fs.exec, path, args, **asked)

    def cli(
        self,
        line: str,
        *,
        cwd: str = "/",
        stdin: bytes = b"",
        limits: Mapping[str, int] | None = None,
        authority: Authority | None = None,
    ) -> Run:
        return self._line(self._fs.cli, line, cwd=cwd, stdin=stdin, limits=limits, authority=authority)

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
        authority: Authority | None = None,
    ) -> Grants:
        return self._result(
            "grant",
            Grants,
            self._fs.grant,
            path,
            principal,
            level,
            request_key=request_key,
            authority=authority,
        )

    def revoke(
        self, path: str, principal: str, *, request_key: str | None = None, authority: Authority | None = None
    ) -> Grants:
        return self._result(
            "revoke", Grants, self._fs.revoke, path, principal, request_key=request_key, authority=authority
        )

    def grants(self, path: str, *, authority: Authority | None = None) -> Grants:
        return self._result("grants", Grants, self._fs.grants, path, authority=authority)

    def set_posture(self, path: str, posture: Posture, *, authority: Authority | None = None) -> Grants:
        return self._result("set_posture", Grants, self._fs.set_posture, path, posture, authority=authority)

    def add_member(
        self,
        group: str,
        member: str,
        *,
        path: str = "/",
        authority: Authority | None = None,
    ) -> Grants:
        return self._result("add_member", Grants, self._fs.add_member, group, member, path=path, authority=authority)

    def remove_member(
        self,
        group: str,
        member: str,
        *,
        path: str = "/",
        authority: Authority | None = None,
    ) -> Grants:
        return self._result(
            "remove_member", Grants, self._fs.remove_member, group, member, path=path, authority=authority
        )

    # -------------------------------------------------------------------
    # Internal helpers
    # -------------------------------------------------------------------

    def _attach(self, fs: AsyncVirtualFileSystem) -> None:
        """Take the router and start the loop thread that will serve it."""
        self._fs = fs
        self._closed = False
        self._warned = False
        self._calls: set[asyncio.Task[Any]] = set()
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._serve, name=LOOP_THREAD_NAME, daemon=True)
        self._thread.start()

    async def _drain_and_close(self) -> None:
        """On the loop: cancel the calls this facade launched and wait for them, then close the router."""
        others = list(self._calls)
        for task in others:
            task.cancel()
        await asyncio.gather(*others, return_exceptions=True)
        await self._fs.close()

    async def _tracked(self, start: Callable[[], Coroutine[Any, Any, T]]) -> T:
        """On the loop: build the call's coroutine and hold its task in ``_calls`` while it runs, however it ends.

        The coroutine is built here, inside the task, so a task cancelled before its first step built none.
        """
        task = asyncio.current_task()
        assert task is not None
        self._calls.add(task)
        try:
            return await start()
        finally:
            self._calls.discard(task)

    def _serve(self) -> None:
        """The loop thread: run until stopped, then shut the loop down here, never on a caller's thread."""
        loop = self._loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_forever()
        finally:
            pending = asyncio.all_tasks(loop)
            for task in pending:
                task.cancel()
            loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.run_until_complete(loop.shutdown_asyncgens())
            loop.run_until_complete(loop.shutdown_default_executor())
            loop.close()

    def _result(
        self, op: Op, answer: type[A], call: Callable[..., Coroutine[Any, Any, A]], *args: Any, **kwargs: Any
    ) -> A:
        """The verb hop: refuse as an empty *answer*, the verb's own, else run the coroutine on the loop and wait."""
        if self._closed:
            return refused(op, classified(ErrorKind.backend_unavailable, detail=CLOSED_DETAIL), answer=answer)
        if threading.get_ident() == self._thread.ident:
            return refused(op, classified(ErrorKind.invalid, detail=LOOP_THREAD_DETAIL), answer=answer)
        self._warn_if_blocking_a_foreign_loop(op)
        return self._submit(functools.partial(call, *args, **kwargs))

    def _line(self, call: Callable[..., Coroutine[Any, Any, Run]], *args: Any, **kwargs: Any) -> Run:
        """The shell's hop: refuse as a classified line, as a verb refuses, else run it on the loop and wait."""
        if self._closed:
            return refused_line(classified(ErrorKind.backend_unavailable, detail=CLOSED_DETAIL))
        if threading.get_ident() == self._thread.ident:
            return refused_line(classified(ErrorKind.invalid, detail=LOOP_THREAD_DETAIL))
        self._warn_if_blocking_a_foreign_loop("cli")
        return self._submit(functools.partial(call, *args, **kwargs))

    def _run(self, call: Callable[..., Coroutine[Any, Any, Run]], *args: Any, **kwargs: Any) -> Run:
        """The hop of ``exec``: this face's refusal lifted to the status of its kind, else the call on the loop."""
        if self._closed:
            fact = classified(ErrorKind.backend_unavailable, detail=CLOSED_DETAIL)
        elif threading.get_ident() == self._thread.ident:
            fact = classified(ErrorKind.invalid, detail=LOOP_THREAD_DETAIL)
        else:
            self._warn_if_blocking_a_foreign_loop("exec")
            return self._submit(functools.partial(call, *args, **kwargs))
        return run_of(refused("exec", fact))

    def _await(self, name: str, call: Callable[..., Coroutine[Any, Any, T]], *args: Any, **kwargs: Any) -> T:
        """The management hop: refuse by raising, else run the coroutine on the loop and wait."""
        if self._closed:
            raise RuntimeError(CLOSED_MANAGEMENT_DETAIL)
        self._refuse_loop_thread()
        self._warn_if_blocking_a_foreign_loop(name)
        return self._submit(functools.partial(call, *args, **kwargs))

    def _refuse_loop_thread(self) -> None:
        if threading.get_ident() == self._thread.ident:
            raise RuntimeError(LOOP_THREAD_DETAIL)

    def _warn_if_blocking_a_foreign_loop(self, op: str) -> None:
        """After the own-thread check, so any running loop seen here is one this call will block."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        if self._warned:
            return
        self._warned = True
        warnings.warn(FOREIGN_LOOP_WARNING.format(op=op), RuntimeWarning, stacklevel=_caller_stacklevel())

    def _submit(self, start: Callable[[], Coroutine[Any, Any, T]]) -> T:
        """Run the coroutine *start* builds on the loop and block; an escaping exception cancels what is in flight."""
        future = asyncio.run_coroutine_threadsafe(self._tracked(start), self._loop)
        try:
            return _wait(future)
        except BaseException:
            future.cancel()
            raise


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _wait(future: Future[T]) -> T:
    """Block the calling thread on the loop's answer; the one seam an interrupt test replaces."""
    return future.result()


def _caller_stacklevel() -> int:
    """The ``stacklevel`` that names the first frame outside the synchronous face: the caller's own line."""
    depth = 1
    frame = sys._getframe(1)
    while frame is not None and frame.f_globals.get("__name__") in _FACADE_MODULES:
        depth += 1
        frame = frame.f_back
    return depth
