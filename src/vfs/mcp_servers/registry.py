"""Lifecycle table for a kernel's connected, reserving, ending, and stranded MCP servers.

:class:`McpRegistry` coordinates ``add_mcp``, ``remove_mcp``, and kernel teardown
under the kernel's mount lock without ever awaiting network I/O or subprocess
startup while that lock is held.

This module is not public.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from vfs.mcp_servers import owner as owner_module
from vfs.mcp_servers.carrier import Carrier
from vfs.mcp_servers.owner import CallOutcome
from vfs.mcp_servers.pool import LOST_DETAIL, MCP_CALLER_CONNECTIONS, Answered, CallerPool, PoolRefusal
from vfs.mcp_servers.snapshot import ResourceReadResult
from vfs.mcp_servers.transport import (
    HttpTarget,
    ValidatedAddArgs,
    require_mcp_sdk,
    resolve_server_target,
    validate_add_mcp_args,
)
from vfs.results import ErrorKind

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterator
    from types import TracebackType

    from vfs.authority import Authority
    from vfs.deadline import Deadline
    from vfs.mcp_servers.owner import ServerOwner, SnapshotFreshness
    from vfs.mcp_servers.snapshot import ServerSnapshot


# ---------------------------------------------------------------------------
# The registry
# ---------------------------------------------------------------------------


class McpRegistry:
    """Lifecycle table for a kernel's connected, reserving, ending, and stranded MCP servers."""

    def __init__(self) -> None:
        self._servers: dict[str, ServerOwner] = {}
        self._pools: dict[str, CallerPool[ServerOwner]] = {}
        self._reserving: dict[str, ServerOwner] = {}
        self._ending: dict[str, ServerOwner | CallerPool[ServerOwner]] = {}
        self._stranded: dict[int, ServerOwner | CallerPool[ServerOwner]] = {}

    @property
    def servers(self) -> dict[str, ServerOwner]:
        """Mapping of currently published server names to their owners."""
        return self._servers

    @property
    def pools(self) -> dict[str, CallerPool[ServerOwner]]:
        """Mapping of published names of servers that act as their caller to their pools."""
        return self._pools

    @property
    def ending(self) -> dict[str, ServerOwner | CallerPool[ServerOwner]]:
        """Mapping of server names currently completing teardown."""
        return self._ending

    def names(self) -> tuple[str, ...]:
        """Return published server names in sorted order, servers that act as their caller included."""
        return tuple(sorted((*self._servers, *self._pools)))

    def view(self, who: Authority) -> CallerServers:
        """The servers *who*'s operation reads: each static server, and its own live connection to each other."""
        return CallerServers(self._servers, self._pools, who)

    async def add(
        self,
        *,
        lock: asyncio.Lock,
        is_open: Callable[[], bool],
        close_timeout: float,
        name: str,
        server: Any,
        list_floor_ms: int | None = None,
        catalogue_bytes: int | None = None,
        resource_bytes: int | None = None,
        in_flight: int | None = None,
        credentials: Any = None,
        caller_connections: int | None = None,
    ) -> None:
        """Reserve *name*, connect and walk outside *lock*, and publish into :attr:`servers`.

        An add whose file system closed meanwhile raises ``ValueError``, unless the add was
        cancelled: a cancelled add releases its reservation and lets the cancellation through.
        """
        if not is_open():
            msg = "Cannot add MCP server: filesystem is closed"
            raise ValueError(msg)
        validated = validate_add_mcp_args(
            name,
            server,
            list_floor_ms=list_floor_ms,
            catalogue_bytes=catalogue_bytes,
            resource_bytes=resource_bytes,
            in_flight=in_flight,
            credentials=credentials,
            caller_connections=caller_connections,
        )
        require_mcp_sdk()
        target = resolve_server_target(validated)
        if validated.credential is not None and isinstance(target, HttpTarget):
            target = dataclasses.replace(target, carrier=Carrier(target.url, validated.credential))
        if validated.store is not None:
            assert isinstance(target, HttpTarget)
            await self._publish_pool(lock, is_open, close_timeout, validated, target)
            return

        async with lock:
            if not is_open():
                msg = "Cannot add MCP server: filesystem is closed"
                raise ValueError(msg)
            self._refuse_taken(name)
            owner = owner_module.create_owner(
                validated.name,
                target,
                list_floor_ms=validated.list_floor_ms,
                catalogue_bytes=validated.catalogue_bytes,
                resource_bytes=validated.resource_bytes,
                in_flight=validated.in_flight,
            )
            self._reserving[name] = owner

        try:
            await owner.start()
        except BaseException as exc:
            # A second cancellation ends the wait for the owner, so a close is left it to wait for.
            if not owner.is_done:
                self._stranded[id(owner)] = owner
                owner.add_done_callback(lambda _done: self.mark_closed(id(owner)))
            async with lock:
                closed_meanwhile = not is_open() or self._reserving.get(name) is not owner
                if self._reserving.get(name) is owner:
                    del self._reserving[name]
            # A cancelled start has joined its owner or left it to a close; the cancellation outranks the close.
            if closed_meanwhile and not isinstance(exc, asyncio.CancelledError):
                await owner.stop(timeout=close_timeout)
                msg = "Cannot add MCP server: filesystem is closed"
                raise ValueError(msg) from None
            raise

        async with lock:
            if not is_open() or self._reserving.get(name) is not owner:
                closed_meanwhile = True
            else:
                closed_meanwhile = False
                del self._reserving[name]
                self._servers[name] = owner

        if closed_meanwhile:
            await owner.stop(timeout=close_timeout)
            msg = "Cannot add MCP server: filesystem is closed"
            raise ValueError(msg)

    async def remove(
        self,
        *,
        lock: asyncio.Lock,
        is_open: Callable[[], bool],
        close_timeout: float,
        name: str,
    ) -> None:
        """Withdraw *name* under *lock* and close its owner within *close_timeout*.

        A connection the server dropped earlier and that has still not ended is not waited for past its
        own close, and does not keep the name taken; the server stays among those a close drains until it has.
        """
        if not isinstance(name, str):
            msg = f"remove_mcp expects a server name str, got {type(name).__name__}"
            raise TypeError(msg)
        async with lock:
            if not is_open():
                msg = "Cannot remove MCP server: filesystem is closed"
                raise ValueError(msg)
            owner: ServerOwner | CallerPool[ServerOwner] | None = self._servers.pop(name, None) or self._pools.pop(
                name, None
            )
            if owner is None:
                msg = f"MCP server {name!r} is not connected"
                raise ValueError(msg)
            self._ending[name] = owner

        def _forget(_done: asyncio.Task[None] | None = None) -> None:
            self._stranded.pop(id(owner), None)

        def _cleanup_ending(_done: asyncio.Task[None] | None = None) -> None:
            if self._ending.get(name) is owner:
                del self._ending[name]
            if isinstance(owner, CallerPool) and not owner.has_left:
                self._stranded[id(owner)] = owner
                owner.add_left_callback(_forget)
            else:
                _forget()

        try:
            await owner.stop(timeout=close_timeout)
        except BaseException:
            async with lock:
                if not owner.is_done:
                    self._stranded[id(owner)] = owner
                    owner.add_done_callback(_cleanup_ending)
                else:
                    _cleanup_ending()
            raise
        else:
            async with lock:
                _cleanup_ending()

    def drain_for_close(self) -> dict[int, ServerOwner | CallerPool[ServerOwner]]:
        """Take ownership of all active, reserving, ending, and stranded servers under the mount lock."""
        targets: dict[int, ServerOwner | CallerPool[ServerOwner]] = dict(self._stranded)
        for owner in (
            *self._servers.values(),
            *self._pools.values(),
            *self._reserving.values(),
            *self._ending.values(),
        ):
            targets.setdefault(id(owner), owner)
        self._servers.clear()
        self._pools.clear()
        self._reserving.clear()
        self._ending.clear()
        self._stranded = dict(targets)
        return targets

    async def close(self, owner: ServerOwner | CallerPool[ServerOwner], *, timeout: float) -> None:
        """End a drained server and join within *timeout* seconds every connection it has, or raise ``TimeoutError``."""
        if isinstance(owner, CallerPool):
            await owner.close(timeout=timeout)
        else:
            await owner.stop(timeout=timeout)

    def mark_closed(self, owner_id: int) -> None:
        """Remove a stopped server from the stranded close table."""
        self._stranded.pop(owner_id, None)

    def _refuse_taken(self, name: str) -> None:
        if name in self._servers or name in self._pools or name in self._reserving or name in self._ending:
            msg = f"MCP server {name!r} is already connected or in transition"
            raise ValueError(msg)

    async def _publish_pool(
        self,
        lock: asyncio.Lock,
        is_open: Callable[[], bool],
        close_timeout: float,
        validated: ValidatedAddArgs,
        target: HttpTarget,
    ) -> None:
        """Publish a server that acts as its caller with no connection: no caller exists yet to ask for."""

        def make_owner(carrier: Carrier) -> ServerOwner:
            return owner_module.create_owner(
                validated.name,
                dataclasses.replace(target, carrier=carrier),
                list_floor_ms=validated.list_floor_ms,
                catalogue_bytes=validated.catalogue_bytes,
                resource_bytes=validated.resource_bytes,
                in_flight=validated.in_flight,
                acts_as_caller=True,
                shelf=pool.shelf,
            )

        pool = CallerPool(
            validated.name,
            target.url,
            validated.store,
            size=validated.caller_connections or MCP_CALLER_CONNECTIONS,
            make_owner=make_owner,
            close_timeout=close_timeout,
            catalogue_bytes=validated.catalogue_bytes,
        )
        async with lock:
            if not is_open():
                msg = "Cannot add MCP server: filesystem is closed"
                raise ValueError(msg)
            self._refuse_taken(validated.name)
            self._pools[validated.name] = pool


# ---------------------------------------------------------------------------
# One caller's servers
# ---------------------------------------------------------------------------


class CallerOwner:
    """One caller's live connection to a server that acts as its caller, as a reader is handed it.

    It reads as the connection's owner does, and asks the host's store before each
    thing it sends for the caller: a read of a body asks at the read, and a call asks
    at :meth:`ask`, before its walk and its place, unless the open it made has just
    asked. The answer is compared with the caller's own token before anything is sent.
    """

    def __init__(
        self, owner: ServerOwner, pool: CallerPool[ServerOwner], who: Authority, *, answered: Answered | None = None
    ) -> None:
        self._owner = owner
        self._pool = pool
        self._who = who
        self._answered = answered

    @property
    def name(self) -> str:
        """Host-assigned server name."""
        return self._owner.name

    @property
    def snapshot(self) -> ServerSnapshot:
        """The caller's own snapshot."""
        return self._owner.snapshot

    @property
    def is_connected(self) -> bool:
        """Whether the caller's connection is live."""
        return self._owner.is_connected

    @property
    def last_walk_failed(self) -> bool:
        """Whether the caller's last walk failed."""
        return self._owner.last_walk_failed

    @property
    def is_stale(self) -> bool:
        """Whether answers from the caller's connection carry a stale-list warning."""
        return self._owner.is_stale

    def maybe_refresh(self) -> None:
        """Start a walk of the caller's connection nobody waits on, where one is due."""
        self._owner.maybe_refresh()

    def signal_stop(self) -> None:
        """Signal the caller's connection to end."""
        self._owner.signal_stop()

    async def stop(self, *, timeout: float) -> None:
        """End the caller's connection within *timeout* seconds."""
        await self._owner.stop(timeout=timeout)

    async def ask(self, deadline: Deadline) -> PoolRefusal | None:
        """Ask the store for the credential of the call about to be sent, unless the open just asked."""
        if self._answered is not None:
            return None
        answer = await self._pool.credential(self._who, deadline)
        if isinstance(answer, PoolRefusal):
            return answer
        self._answered = answer
        return None

    async def ensure_fresh_snapshot(self, deadline: Deadline) -> SnapshotFreshness:
        """Await a due walk of the caller's connection; a walk this starts carries the answer :meth:`ask` got."""
        answered = self._answered
        credential = answered.credential if answered is not None else None
        freshness = await self._owner.ensure_fresh_snapshot(deadline, credential=credential)
        if freshness == "refused" and answered is not None:
            self._answered = None
            await self._pool.refused(self._who, self._owner, answered, deadline)
        return freshness

    async def read_resource(self, uri: str, deadline: Deadline) -> ResourceReadResult:
        """Ask the store, then fetch *uri* over the caller's connection carrying the answer."""
        refusal = await self.ask(deadline)
        if refusal is not None:
            return ResourceReadResult(error_kind=refusal.kind, detail=refusal.detail)
        answered, self._answered = self._answered, None
        assert answered is not None
        result = await self._owner.read_resource(uri, deadline, credential=answered.credential)
        if result.credential_refused:
            await self._pool.refused(self._who, self._owner, answered, deadline)
        return result

    async def call_tool(
        self,
        *,
        tool_name: str,
        expected_digest: str,
        arguments: dict[str, Any],
        deadline: Deadline,
        commit_claim: Callable[[Deadline], Awaitable[CallOutcome | None]],
    ) -> CallOutcome:
        """Send one call over the caller's connection carrying the credential :meth:`ask` was answered."""
        refusal = await self.ask(deadline)
        if refusal is not None:
            return CallOutcome.unsent(refusal.kind, refusal.exit_code, refusal.detail)
        answered, self._answered = self._answered, None
        assert answered is not None
        outcome = await self._owner.call_tool(
            tool_name=tool_name,
            expected_digest=expected_digest,
            arguments=arguments,
            deadline=deadline,
            commit_claim=commit_claim,
            credential=answered.credential,
        )
        if outcome.credential_refused:
            await self._pool.refused(self._who, self._owner, answered, deadline)
        return outcome


class CallerServers(Mapping[str, "ServerOwner | CallerOwner"]):
    """The servers one operation of one caller reads, used as a ``with`` block.

    It maps each static server's name to its owner, and the name of each server
    that acts as its caller to the owner of this caller's live connection, where
    it holds one. A server of the second kind with no live connection is absent
    from the mapping and is reached through :meth:`open`. Each connection of this
    caller read through the mapping or opened is counted in use until the block
    ends, so it is closed neither for room nor for idleness meanwhile.
    """

    def __init__(
        self, static: Mapping[str, ServerOwner], pools: Mapping[str, CallerPool[ServerOwner]], who: Authority
    ) -> None:
        self._static = static
        self._pools = pools
        self._who = who
        self._uses = contextlib.ExitStack()
        self._used: set[str] = set()

    def __enter__(self) -> CallerServers:
        return self

    def __exit__(
        self, kind: type[BaseException] | None, value: BaseException | None, traceback: TracebackType | None
    ) -> None:
        self._uses.close()

    def __getitem__(self, name: str) -> ServerOwner | CallerOwner:
        owner = self._static.get(name)
        if owner is not None:
            return owner
        pool = self._pools.get(name)
        live = pool.live_owner(self._who) if pool is not None else None
        if pool is None or live is None:
            raise KeyError(name)
        self._use(pool)
        return CallerOwner(live, pool, self._who)

    def __iter__(self) -> Iterator[str]:
        live = (name for name, pool in self._pools.items() if pool.live_owner(self._who) is not None)
        return iter(sorted((*self._static, *live)))

    def __len__(self) -> int:
        return sum(1 for _ in self)

    def acts_as_caller(self, name: str) -> bool:
        """Whether *name* is a server that acts as its caller."""
        return name in self._pools

    def unopened(self) -> tuple[str, ...]:
        """The servers that act as their caller with which this caller holds no live connection, in order."""
        return tuple(sorted(name for name, pool in self._pools.items() if pool.live_owner(self._who) is None))

    async def open(self, name: str, deadline: Deadline) -> CallerOwner | PoolRefusal:
        """Open, or join the open of, this caller's connection to the server *name*, and count it in use.

        The credential the open asked for is the one the operation's first request carries. A server
        removed before its open starts is answered as a lost connection.
        """
        pool = self._pools.get(name)
        if pool is None:
            return PoolRefusal(ErrorKind.backend_unavailable, 126, LOST_DETAIL)
        opened = await pool.open(self._who, deadline)
        if isinstance(opened, PoolRefusal):
            return opened
        self._use(pool)
        owner, answered = opened
        return CallerOwner(owner, pool, self._who, answered=answered)

    def _use(self, pool: CallerPool[ServerOwner]) -> None:
        if pool.name not in self._used:
            self._used.add(pool.name)
            self._uses.enter_context(pool.using(self._who))
