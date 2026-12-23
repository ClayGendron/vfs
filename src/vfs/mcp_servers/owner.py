"""Connection owner task, snapshot walks, live resource reads, and single-send tool calls.

Each connected MCP server is owned by a single :class:`ServerOwner` task that
enters and leaves the MCP SDK ``Client`` in that same task for its whole life.
Resource reads and tool calls each draw from their own ``in_flight`` semaphore
so held tool calls never starve live resource reads.

This module is not public.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
from collections import deque
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, Protocol, TypeVar, runtime_checkable

from pydantic import ValidationError

from vfs.deadline import Deadline
from vfs.mcp_servers.carrier import (
    ACTIVE_CREDENTIAL,
    ECHO_CALL_DETAIL,
    ECHO_READ_DETAIL,
    mark_credentialed_task,
    resource_reply_holds_credential,
    tool_reply_holds_credential,
    value_holds_credential,
    warn_withheld,
)
from vfs.mcp_servers.pool import (
    CALLER_REFUSED_DETAIL,
    INBOUND_TOKEN_DETAIL,
    SnapshotShelf,
    forwards_inbound_token,
    is_inbound_token,
)
from vfs.mcp_servers.reply import BytesReplyBlock, TextReplyBlock
from vfs.mcp_servers.snapshot import (
    MCP_CATALOGUE_BYTES,
    MCP_CONNECT_MS,
    MCP_IN_FLIGHT,
    MCP_LIST_FLOOR_MS,
    MCP_LIST_PAGES,
    MCP_MAX_TTL_MS,
    MCP_RESOURCE_BYTES,
    MCP_SNAPSHOT_OFFLOAD_BYTES,
    DescriptorJson,
    ResourceReadResult,
    ServerSnapshot,
    build_snapshot,
    compact_descriptor_json,
    resource_id_of,
)
from vfs.mcp_servers.transport import (
    ACTIVE_HTTP_OBS,
    CODE_METHOD_NOT_FOUND,
    IN_DOUBT_DETAIL,
    UNREADABLE_REPLY_DETAIL,
    HttpObservation,
    HttpTarget,
    ServerTarget,
    StdioTarget,
    ValidatedAddArgs,
    breaks_connection,
    breaks_connection_exc,
    build_http_transport,
    classify_call_error,
    classify_connect_error,
    classify_credentialed_refusal,
    decode_resource_reply,
    extract_raw_tool_reply,
    frame_bytes_for,
    open_mcp_client,
    require_mcp_sdk,
    resolve_server_target,
    unwrap_exceptions,
    validate_add_mcp_args,
)
from vfs.offload import call_offloaded, offload_pool
from vfs.results import ErrorKind
from vfs.storage.request_keys import digest

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Awaitable, Callable

    from vfs.credentials import Credential
    from vfs.mcp_servers.carrier import Carrier
    from vfs.mcp_servers.reply import RawToolReply

_log: Final = logging.getLogger(__name__)
_T = TypeVar("_T")

# Initial and maximum exponential reconnect backoff in milliseconds.
_BACKOFF_INITIAL_MS: Final = 250
_BACKOFF_MAX_MS: Final = 30_000
# Most milliseconds spent leaving a client, such as a session DELETE a server holds open.
_LEAVE_MS: Final = 5_000

SnapshotFreshness = Literal["ok", "walk_failed", "walk_blocked", "timeout", "disconnected", "refused", "too_large"]


# ---------------------------------------------------------------------------
# CallOutcome, ServerSource protocol, ServerOwner, and factory
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CallOutcome:
    """Outcome of one :meth:`ServerOwner.call_tool` dispatch, carrying reply or failure and claim state."""

    reply: RawToolReply | None = None
    error_kind: ErrorKind | None = None
    exit_code: int = 0
    detail: str | None = None
    settled: bool = True
    claim_committed: bool = True
    # Set where the server answered 401 to this call's own credential on a connection that acts as its caller.
    credential_refused: bool = False

    @classmethod
    def unsent(cls, kind: ErrorKind, exit_code: int, detail: str) -> CallOutcome:
        """Build a refusal answered before the call claim was committed: nothing was sent and nothing is settled."""
        return cls(error_kind=kind, exit_code=exit_code, detail=detail, settled=False, claim_committed=False)


@runtime_checkable
class ServerSource(Protocol):
    """Minimal read/refresh interface consumed by directory dispatch (enabling SDK-free test doubles)."""

    @property
    def name(self) -> str: ...

    @property
    def snapshot(self) -> ServerSnapshot: ...

    @property
    def is_connected(self) -> bool: ...

    @property
    def last_walk_failed(self) -> bool: ...

    @property
    def is_stale(self) -> bool: ...

    def maybe_refresh(self) -> None: ...

    async def read_resource(self, uri: str, deadline: Deadline) -> ResourceReadResult: ...

    def signal_stop(self) -> None: ...

    async def stop(self, *, timeout: float) -> None: ...


class ServerOwner:
    """Single-task connection owner for one connected MCP server.

    A snapshot is walked again no sooner than ``list_floor_ms``. An error the
    server sends for a resource read marks the snapshot due at once, so the first
    walk after it notices a resource the server dropped; such a forced walk runs
    at most once a floor, and a refusal inside that floor keeps the mark for the
    first walk the floor allows, so a server that keeps refusing a resource it
    still lists costs one walk a floor, not one a read.
    """

    def __init__(
        self,
        name: str,
        target: ServerTarget,
        *,
        list_floor_ms: int = MCP_LIST_FLOOR_MS,
        catalogue_bytes: int = MCP_CATALOGUE_BYTES,
        resource_bytes: int = MCP_RESOURCE_BYTES,
        in_flight: int = MCP_IN_FLIGHT,
        uri_namer: Callable[[str], str] = resource_id_of,
        acts_as_caller: bool = False,
        shelf: SnapshotShelf | None = None,
    ) -> None:
        self._name = name
        self._acts_as_caller = acts_as_caller
        self._shelf = shelf
        self._lists_too_large = False
        self._target = target
        self._list_floor_ms = list_floor_ms
        self._catalogue_bytes = catalogue_bytes
        self._resource_bytes = resource_bytes
        self._in_flight = in_flight
        self._frame_bytes = frame_bytes_for(catalogue_bytes, resource_bytes)
        self._uri_namer = uri_namer
        self._carrier: Carrier | None = target.carrier if isinstance(target, HttpTarget) else None
        self._credential_refused = False
        # The server answered 401 to the standing stream of the current connection.
        self._stream_refused = False

        self._snapshot: ServerSnapshot | None = None
        # The walk's own time and time to live, since a shared snapshot is no one walk's.
        self._taken_at = 0.0
        self._min_ttl_ms = 0
        self._connected = False
        self._last_walk_failed = False
        self._walk_failed_logged = False
        self._last_walk_attempt_at: float | None = None
        self._forced_due = False
        self._last_forced_walk_at: float | None = None
        self._walking = False
        self._reconnecting = False
        self._backoff_ms = _BACKOFF_INITIAL_MS
        self._next_reconnect_at = 0.0
        self._stopped = False
        self._break_requested = False
        self._generation = 0

        self._in_flight_sem = asyncio.Semaphore(in_flight)
        self._call_sem = asyncio.Semaphore(in_flight)
        self._calls_held = 0
        self._wake_event = asyncio.Event()
        self._reconnect_event = asyncio.Event()
        self._pending_cmds: deque[_WalkCmd | _ReadCmd | _CallCmd] = deque()
        self._walk_waiters: list[asyncio.Future[bool]] = []
        self._current_walk: _WalkCmd | None = None
        self._active_connect_scope: asyncio.Timeout | None = None
        self._initial_ready: asyncio.Future[None] | None = None
        self._reconnect_waiter: asyncio.Future[bool] | None = None
        self._owner_task: asyncio.Task[None] | None = None

    @property
    def name(self) -> str:
        """Host-assigned server name."""
        return self._name

    @property
    def snapshot(self) -> ServerSnapshot:
        """Latest published immutable snapshot."""
        assert self._snapshot is not None, "ServerOwner snapshot accessed before start()"
        return self._snapshot

    @property
    def carrier(self) -> Carrier | None:
        """The carrier of this connection's credential, or ``None`` for a server connected with none."""
        return self._carrier

    @property
    def credential_refused(self) -> bool:
        """Whether the server answered 401 to the first connection, which carried the open's credential."""
        return self._credential_refused

    @property
    def lists_too_large(self) -> bool:
        """Whether the first walk's lists did not fit beside the snapshots the server's other connections hold."""
        return self._lists_too_large

    @property
    def has_snapshot(self) -> bool:
        """Whether a snapshot has been published, so :attr:`snapshot` may be read."""
        return self._snapshot is not None

    @property
    def is_connected(self) -> bool:
        """Whether the owner currently holds a live, unbroken connection."""
        return self._connected

    @property
    def last_walk_failed(self) -> bool:
        """Whether the most recent snapshot walk failed."""
        return self._last_walk_failed

    @property
    def free_call_places(self) -> int:
        """How many of the connection's ``in_flight`` call places no call holds now."""
        return self._in_flight - self._calls_held

    @property
    def is_walking(self) -> bool:
        """Whether a snapshot walk is currently running."""
        return self._walking

    @property
    def is_stale(self) -> bool:
        """Whether answers from this server should carry a stale-list warning."""
        return (not self._connected) or self._last_walk_failed

    @property
    def is_done(self) -> bool:
        """Whether the owner task has finished exiting."""
        return self._owner_task is None or self._owner_task.done()

    def add_done_callback(self, callback: Callable[[asyncio.Task[None]], None]) -> None:
        """Attach a callback invoked once the owner task completes."""
        if self._owner_task is not None:
            self._owner_task.add_done_callback(callback)

    async def start(self) -> None:
        """Start the owner task and await the initial connection and first walk, or raise ``ConnectionError``."""
        loop = asyncio.get_running_loop()
        self._initial_ready = loop.create_future()
        self._owner_task = asyncio.create_task(self._run(), name=f"vfs-mcp-owner-{self._name}")
        try:
            await self._initial_ready
        except asyncio.CancelledError:
            self.signal_stop()
            await self._join_unshielded()
            raise
        except Exception:
            await self._join_unshielded()
            raise

    def signal_stop(self) -> None:
        """Signal the owner task to cancel in-flight work and leave its client cleanly."""
        self._stopped = True
        self._wake_event.set()
        self._reconnect_event.set()
        scope = self._active_connect_scope
        self._active_connect_scope = None
        if scope is not None:
            with contextlib.suppress(RuntimeError):
                scope.reschedule(-1.0)

    async def stop(self, *, timeout: float | None) -> None:
        """Signal the owner to stop and join it within *timeout* seconds, or however long it takes for ``None``."""
        self.signal_stop()
        task = self._owner_task
        if task is None or task.done():
            return
        await asyncio.wait_for(asyncio.shield(task), timeout=timeout)

    def maybe_refresh(self) -> None:
        """Trigger a non-blocking walk or eligible reconnect if needed; never waits."""
        if self._stopped or self._snapshot is None or self._carries_inbound():
            return
        now = _now()
        if not self._connected:
            if not self._reconnecting and now >= self._next_reconnect_at:
                self._start_reconnect()
            return
        if self._walking:
            return
        if not self._snapshot_is_due(now):
            return
        self._queue_walk(_WalkCmd())

    async def walk_now(self) -> bool:
        """Run or join one awaited walk on the current connection and return whether it published a new snapshot."""
        if self._stopped or not self._connected:
            return False
        loop = asyncio.get_running_loop()
        waiter: asyncio.Future[bool] = loop.create_future()
        self._walk_waiters.append(waiter)
        if not self._walking:
            self._queue_walk(_WalkCmd())
        return await waiter

    async def ensure_fresh_snapshot(
        self, deadline: Deadline, *, credential: Credential | None = None
    ) -> SnapshotFreshness:
        """Await a due snapshot walk under *deadline*, sharing concurrent walks or refusing when floor-blocked.

        A walk this call starts carries *credential*, its own operation's, and answers ``refused`` where the
        server answered it 401 on a connection that acts as its caller; a walk it joins carries none of it.
        """
        if self._stopped:
            return "disconnected"
        if not self._connected or self._carries_inbound():
            return "ok"
        # The room the operation's own request needs anyway, so a walk it starts can carry its credential.
        if not await self._room_for(credential, deadline):
            return "timeout"
        if self._walking:
            return await self._await_current_walk(deadline)
        now = _now()
        if not self._snapshot_needs_refresh(now):
            return "ok"
        if not self._walk_allowed_now(now):
            return "walk_blocked"
        if deadline.expired():
            return "timeout"
        loop = asyncio.get_running_loop()
        waiter: asyncio.Future[bool] = loop.create_future()
        self._walk_waiters.append(waiter)
        cmd = _WalkCmd(credential=credential)
        self._queue_walk(cmd)
        freshness = await self._wait_for_walk_future(waiter, deadline)
        if freshness == "walk_failed" and cmd.refused:
            return "refused" if credential is not None else "disconnected"
        if freshness == "walk_failed" and cmd.too_large:
            return "too_large"
        return freshness

    async def read_resource(
        self, uri: str, deadline: Deadline, *, credential: Credential | None = None
    ) -> ResourceReadResult:
        """Fetch *uri* from the server under *deadline*, occupying one of the server's read ``in_flight`` places.

        *credential* is the one the read's own operation was answered by its caller's store; the read's
        request carries it, and a read whose credential would be one past the carrier's bound waits for room.
        """
        if self._stopped:
            return ResourceReadResult(error_kind=ErrorKind.backend_unavailable, detail="the server is disconnected")
        if self._forwards_inbound():
            return ResourceReadResult(error_kind=ErrorKind.unavailable, detail=INBOUND_TOKEN_DETAIL)
        if deadline.expired() or not await self._room_for(credential, deadline):
            return ResourceReadResult(error_kind=ErrorKind.timeout, detail="the resource read timed out")
        try:
            async with asyncio.timeout(deadline.remaining()):
                await self._in_flight_sem.acquire()
        except TimeoutError:
            return ResourceReadResult(error_kind=ErrorKind.timeout, detail="the resource read timed out")

        try:
            if self._stopped:
                return ResourceReadResult(error_kind=ErrorKind.backend_unavailable, detail="the server is disconnected")
            if not self._connected:
                reconnected = await self._join_or_start_reconnect(deadline)
                if reconnected is None:
                    return ResourceReadResult(error_kind=ErrorKind.timeout, detail="the resource read timed out")
                if not reconnected or not self._connected:
                    return ResourceReadResult(
                        error_kind=ErrorKind.backend_unavailable, detail="the server could not be reached"
                    )
            if deadline.expired():
                return ResourceReadResult(error_kind=ErrorKind.timeout, detail="the resource read timed out")

            loop = asyncio.get_running_loop()
            reply: asyncio.Future[ResourceReadResult] = loop.create_future()
            cmd = _ReadCmd(uri=uri, deadline=deadline, reply=reply, credential=credential)
            self._pending_cmds.append(cmd)
            self._wake_event.set()
            try:
                async with asyncio.timeout(deadline.remaining()):
                    return await asyncio.shield(reply)
            except TimeoutError:
                cmd.cancel()
                return ResourceReadResult(error_kind=ErrorKind.timeout, detail="the resource read timed out")
            except asyncio.CancelledError:
                cmd.cancel()
                raise
        finally:
            self._in_flight_sem.release()

    async def call_tool(
        self,
        *,
        tool_name: str,
        expected_digest: str,
        arguments: dict[str, Any],
        deadline: Deadline,
        commit_claim: Callable[[Deadline], Awaitable[CallOutcome | None]],
        credential: Credential | None = None,
    ) -> CallOutcome:
        """Acquire a call place, verify descriptor digest, commit the claim, and send exactly one ``tools/call``.

        *credential*, where given, is the one the call's own operation was answered by its caller's
        store; the call's request carries it.
        """
        if self._stopped:
            return CallOutcome.unsent(ErrorKind.backend_unavailable, 126, "the server is disconnected")
        if self._forwards_inbound():
            return CallOutcome.unsent(ErrorKind.unavailable, 126, INBOUND_TOKEN_DETAIL)
        if deadline.expired() or not await self._room_for(credential, deadline):
            return CallOutcome.unsent(ErrorKind.timeout, 124, "the call timed out; the call was not sent")
        try:
            async with asyncio.timeout(deadline.remaining()):
                await self._call_sem.acquire()
        except TimeoutError:
            return CallOutcome.unsent(ErrorKind.timeout, 124, "the call timed out; the call was not sent")

        self._calls_held += 1
        try:
            if self._stopped:
                return CallOutcome.unsent(ErrorKind.backend_unavailable, 126, "the server is disconnected")
            if not self._connected:
                reconnected = await self._join_or_start_reconnect(deadline)
                if reconnected is None:
                    return CallOutcome.unsent(ErrorKind.timeout, 124, "the call timed out; the call was not sent")
                if not reconnected or not self._connected:
                    return CallOutcome.unsent(ErrorKind.backend_unavailable, 126, "the server could not be reached")

            # No await between reading the latest descriptor digest and starting the claim commit.
            if self._last_walk_failed:
                return CallOutcome.unsent(
                    ErrorKind.backend_unavailable, 126, "the server's list could not be read; the call was not sent"
                )
            snap = self._snapshot
            assert snap is not None
            latest = snap.tools.get(tool_name)
            if latest is None:
                return CallOutcome.unsent(ErrorKind.not_found, 127, "tool not found")
            if latest.descriptor_digest != expected_digest:
                return CallOutcome.unsent(
                    ErrorKind.conflict,
                    126,
                    "the tool changed while the call was prepared; read its manual again",
                )
            if self._stopped or not self._connected or self._break_requested:
                return CallOutcome.unsent(ErrorKind.backend_unavailable, 126, "the server is disconnected")
            if deadline.expired():
                return CallOutcome.unsent(ErrorKind.timeout, 124, "the call timed out; the call was not sent")

            commit_refusal = await commit_claim(deadline)
            if commit_refusal is not None:
                return commit_refusal

            if self._stopped or not self._connected or self._break_requested:
                return _committed_unsent(
                    ErrorKind.backend_unavailable, 126, "the server is disconnected; the call was not sent"
                )
            if deadline.expired():
                return _committed_unsent(ErrorKind.timeout, 124, "the call timed out; the call was not sent")

            loop = asyncio.get_running_loop()
            reply: asyncio.Future[CallOutcome] = loop.create_future()
            cmd = _CallCmd(
                tool_name=tool_name, arguments=arguments, deadline=deadline, reply=reply, credential=credential
            )
            self._pending_cmds.append(cmd)
            self._wake_event.set()
            try:
                async with asyncio.timeout(deadline.remaining()):
                    return await asyncio.shield(reply)
            except TimeoutError:
                if reply.done() and not reply.cancelled():
                    return reply.result()
                cmd.timed_out = True
                cmd.cancel()
                detail = (
                    "the call timed out; the tool may have run"
                    if cmd.entered
                    else "the call timed out; the call was not sent"
                )
                return _committed_unsent(ErrorKind.timeout, 124, detail)
            except asyncio.CancelledError:
                cmd.caller_cancelled = True
                cmd.cancel()
                raise
        finally:
            self._calls_held -= 1
            self._call_sem.release()

    # -------------------------------------------------------------------
    # Internal owner loop and request helpers
    # -------------------------------------------------------------------

    async def _room_for(self, credential: Credential | None, deadline: Deadline) -> bool:
        """Wait under *deadline* for the carrier to have room for *credential*; ``True`` with none to keep."""
        if credential is None or self._carrier is None:
            return True
        return await self._carrier.wait_for_room(credential, deadline)

    def _carry(self, credential: Credential | None) -> int | None:
        """Hand the carrier this request's credential in the sending task; ``-1`` where there is none to hand."""
        if credential is None or self._carrier is None:
            return -1
        number = self._carrier.begin(credential)
        if number is not None:
            ACTIVE_CREDENTIAL.set(credential)
        return number

    def _uncarry(self, number: int | None) -> None:
        if number is not None and number >= 0 and self._carrier is not None:
            self._carrier.end(number)

    def _forwards_inbound(self) -> bool:
        """Whether this connection's credential is the token the current served request's caller sent."""
        return self._carrier is not None and forwards_inbound_token(self._name, self._carrier.last)

    def _carries_inbound(self) -> bool:
        """The comparison of :meth:`_forwards_inbound` with nothing logged, for a walk that refuses no one."""
        return self._carrier is not None and is_inbound_token(self._carrier.last)

    async def _join_unshielded(self) -> None:
        task = self._owner_task
        if task is None or task.done():
            return
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await asyncio.shield(task)

    def _snapshot_needs_refresh(self, now: float) -> bool:
        assert self._snapshot is not None
        if self._forced_walk_due(now) or self._last_walk_failed:
            return True
        effective_ms = max(self._list_floor_ms, self._min_ttl_ms)
        return (now - self._taken_at) >= (effective_ms / 1000.0)

    def _forced_walk_due(self, now: float) -> bool:
        if not self._forced_due:
            return False
        last = self._last_forced_walk_at
        return last is None or (now - last) >= (self._list_floor_ms / 1000.0)

    def _walk_allowed_now(self, now: float) -> bool:
        if self._forced_walk_due(now) or self._last_walk_attempt_at is None:
            return True
        return (now - self._last_walk_attempt_at) >= (self._list_floor_ms / 1000.0)

    def _snapshot_is_due(self, now: float) -> bool:
        assert self._snapshot is not None
        if self._forced_walk_due(now):
            return True
        if not self._walk_allowed_now(now):
            return False
        effective_ms = max(self._list_floor_ms, self._min_ttl_ms)
        return (now - self._taken_at) >= (effective_ms / 1000.0)

    async def _await_current_walk(self, deadline: Deadline) -> SnapshotFreshness:
        if deadline.expired():
            return "timeout"
        joined = self._current_walk
        loop = asyncio.get_running_loop()
        waiter: asyncio.Future[bool] = loop.create_future()
        self._walk_waiters.append(waiter)
        freshness = await self._wait_for_walk_future(waiter, deadline)
        # A joiner of a walk the server refused sent nothing of its own: it is answered a lost connection.
        if freshness == "walk_failed" and joined is not None and joined.refused:
            return "disconnected"
        return freshness

    def _queue_walk(self, cmd: _WalkCmd) -> None:
        self._walking = True
        self._current_walk = cmd
        self._pending_cmds.append(cmd)
        self._wake_event.set()

    async def _wait_for_walk_future(self, waiter: asyncio.Future[bool], deadline: Deadline) -> SnapshotFreshness:
        try:
            async with asyncio.timeout(deadline.remaining()):
                succeeded = await asyncio.shield(waiter)
        except TimeoutError:
            return "timeout"
        return "ok" if succeeded else "walk_failed"

    def _start_reconnect(self) -> asyncio.Future[bool]:
        loop = asyncio.get_running_loop()
        if self._reconnect_waiter is None or self._reconnect_waiter.done():
            self._reconnect_waiter = loop.create_future()
        self._reconnecting = True
        self._reconnect_event.set()
        return self._reconnect_waiter

    async def _join_or_start_reconnect(self, deadline: Deadline) -> bool | None:
        """Join an in-flight reconnect or start an eligible one; returns ``None`` on deadline timeout."""
        if self._reconnecting and self._reconnect_waiter is not None and not self._reconnect_waiter.done():
            waiter = self._reconnect_waiter
        elif _now() >= self._next_reconnect_at:
            waiter = self._start_reconnect()
        else:
            return False
        try:
            async with asyncio.timeout(deadline.remaining()):
                return await asyncio.shield(waiter)
        except TimeoutError:
            return None

    async def _run(self) -> None:
        if self._carrier is not None:
            mark_credentialed_task()
        initial = True
        try:
            while not self._stopped:
                self._generation += 1
                gen = self._generation
                self._break_requested = False
                if self._stream_refused and self._carrier is not None:
                    self._carrier.resume()
                self._stream_refused = False
                connect_deadline = Deadline.after(MCP_CONNECT_MS / 1000.0)
                client, settled = None, False
                try:
                    async with contextlib.AsyncExitStack() as stack:
                        client = await self._connect_and_walk_initial(stack, connect_deadline, initial=initial)
                        settled = True
                        if client is not None:
                            initial = False
                            await self._serve_connected(client, gen)
                except BaseException as exc:
                    if not self._stopped:
                        if _all_cancelled(exc):
                            if self._initial_ready is not None and not self._initial_ready.done():
                                self._initial_ready.cancel()
                            raise
                        # A connection that served is tried again at once; a failed one keeps the wait it set.
                        if client is not None:
                            self._next_reconnect_at = 0.0
                        elif not settled:
                            # The SDK cancelled the first walk for a fault of its transport, which is raised here.
                            refused = self._carrier is not None and self._stream_refused
                            self._fail_connect(exc, "connect", initial=initial, refused=refused)
                        _log.warning("mcp server %s: connection lost", self._name)
                finally:
                    self._connected = False
                    self._walking = False

                if self._stopped or initial:
                    return
                await self._wait_for_reconnect_trigger()
        finally:
            self._fail_pending_cmds()
            if self._reconnect_waiter is not None and not self._reconnect_waiter.done():
                self._reconnect_waiter.set_result(False)
            self._reconnecting = False
            if self._initial_ready is not None and not self._initial_ready.done():
                self._initial_ready.set_exception(ConnectionError(f"{self._name}: could not be reached"))

    async def _wait_for_reconnect_trigger(self) -> None:
        while not self._stopped and not self._reconnecting:
            self._reconnect_event.clear()
            await self._reconnect_event.wait()

    async def _connect_and_walk_initial(
        self,
        stack: contextlib.AsyncExitStack,
        deadline: Deadline,
        *,
        initial: bool,
    ) -> Any | None:
        obs = HttpObservation()
        token = ACTIVE_HTTP_OBS.set(obs)
        phase = "connect"
        scope = asyncio.timeout(deadline.remaining())
        self._active_connect_scope = scope
        leave = _ClientLeave(self._name, deadline)
        try:
            async with scope:
                client = await stack.enter_async_context(leave.around(self._open_client()))
                phase = "walk"
                walked = await self._walk_client(client, deadline)
                snap = self._shelve(walked)
        except BaseException as exc:
            self._active_connect_scope = None
            if self._stopped:
                if self._initial_ready is not None and not self._initial_ready.done():
                    self._initial_ready.set_exception(RuntimeError("MCP server owner stopped"))
                return None
            if isinstance(exc, asyncio.CancelledError):
                # Whose cancellation it is shows once the client is left: the SDK's comes out as the fault it had.
                raise
            refused = self._carrier is not None and (obs.status_code == 401 or self._stream_refused)
            self._fail_connect(exc, phase, initial=initial, refused=refused)
            return None
        finally:
            obs.clear_body()
            self._active_connect_scope = None
            ACTIVE_HTTP_OBS.reset(token)

        leave.connect_deadline = None
        self._publish_snapshot(snap, walked)
        self._connected = True
        self._backoff_ms = _BACKOFF_INITIAL_MS
        self._next_reconnect_at = 0.0
        self._reconnecting = False
        if initial and self._initial_ready is not None and not self._initial_ready.done():
            self._initial_ready.set_result(None)
        if self._reconnect_waiter is not None and not self._reconnect_waiter.done():
            self._reconnect_waiter.set_result(True)
        return client

    def _fail_connect(self, exc: BaseException, phase: str, *, initial: bool, refused: bool) -> None:
        """Answer who waits for a connect that failed, and after a failed reconnect set the wait before the next."""
        if initial:
            self._credential_refused = refused
            err = classify_connect_error(self._name, self._target, phase, exc, credential_refused=refused)
            if self._initial_ready is not None and not self._initial_ready.done():
                self._initial_ready.set_exception(err)
            return
        self._next_reconnect_at = _now() + (self._backoff_ms / 1000.0)
        self._backoff_ms = min(self._backoff_ms * 2, _BACKOFF_MAX_MS)
        self._reconnecting = False
        if self._reconnect_waiter is not None and not self._reconnect_waiter.done():
            self._reconnect_waiter.set_result(False)

    async def _serve_connected(self, client: Any, generation: int) -> None:
        subtasks: set[asyncio.Task[None]] = set()
        active_cmds: set[_ReadCmd | _CallCmd] = set()
        try:
            while not self._stopped and not self._break_requested:
                while self._pending_cmds:
                    cmd = self._pending_cmds.popleft()
                    if isinstance(cmd, _WalkCmd):
                        task = asyncio.create_task(self._run_walk_cmd(client, generation, cmd))
                        subtasks.add(task)
                        task.add_done_callback(subtasks.discard)
                    elif isinstance(cmd, _ReadCmd):
                        if cmd.cancelled or cmd.reply.done():
                            continue
                        task = asyncio.create_task(self._run_read_cmd(client, generation, cmd))
                        cmd.task = task
                        subtasks.add(task)
                        active_cmds.add(cmd)
                        task.add_done_callback(lambda t, c=cmd: (subtasks.discard(t), active_cmds.discard(c)))
                    else:
                        if cmd.cancelled or cmd.reply.done():
                            continue
                        task = asyncio.create_task(self._run_call_cmd(client, generation, cmd))
                        cmd.task = task
                        subtasks.add(task)
                        active_cmds.add(cmd)
                        task.add_done_callback(lambda t, c=cmd: (subtasks.discard(t), active_cmds.discard(c)))
                self._wake_event.clear()
                await self._wake_event.wait()
        finally:
            # Nothing serves a request queued from here on, so a later read or call reconnects instead.
            self._connected = False
            for task in list(subtasks):
                task.cancel()
            try:
                if subtasks:
                    await asyncio.gather(*subtasks, return_exceptions=True)
            finally:
                # The SDK cancels this task again while it waits, and what is queued is answered all the same.
                for cmd in list(active_cmds):
                    _fail_disconnected_cmd(cmd)
                self._fail_pending_cmds()

    def _fail_pending_cmds(self) -> None:
        while self._pending_cmds:
            cmd = self._pending_cmds.popleft()
            if isinstance(cmd, (_ReadCmd, _CallCmd)):
                _fail_disconnected_cmd(cmd)
        self._resolve_walk_waiters(False)

    def _resolve_walk_waiters(self, succeeded: bool) -> None:
        waiters = self._walk_waiters
        self._walk_waiters = []
        for waiter in waiters:
            if not waiter.done():
                waiter.set_result(succeeded)

    def _refused_as_caller(self, obs: HttpObservation) -> bool:
        """Whether the server answered 401 to a request of a connection that acts as its caller."""
        return self._acts_as_caller and obs.status_code == 401

    def _end_refused(self, generation: int) -> None:
        """End a connection whose caller's credential was refused, with no closing request and no reconnect."""
        if self._carrier is not None:
            self._carrier.stop()
        self._request_break(generation)
        self.signal_stop()

    def _open_client(self) -> contextlib.AbstractAsyncContextManager[Any]:
        """The client of the next connection; a credentialed one tells the owner of its stream's 401."""
        if self._carrier is None:
            return open_mcp_client(self._target, frame_bytes=self._frame_bytes)
        refused = partial(self._on_stream_refused, self._generation)
        return open_mcp_client(self._target, frame_bytes=self._frame_bytes, on_stream_refused=refused)

    def _on_stream_refused(self, generation: int) -> None:
        """The server answered 401 to a GET of connection *generation*'s standing stream: stop it and end it.

        The carrier stops every later request of the connection, so the SDK's next attempt sends nothing.
        A live connection of a caller ends with no closing request and no reconnect, and a static one breaks;
        neither answers a caller. During a connect, the connect fails at once, as a 401 to it would.
        """
        if generation != self._generation or self._stopped:
            return
        if self._carrier is not None:
            self._carrier.stop()
        self._stream_refused = True
        opening = self._initial_ready is not None and not self._initial_ready.done()
        live_or_reconnecting = self._connected or not opening
        # A caller's live or reconnecting connection ends; during its first open the open is refused below.
        if self._acts_as_caller and live_or_reconnecting:
            self._end_refused(generation)
            return
        if self._connected:
            self._request_break(generation)
            return
        scope = self._active_connect_scope
        if scope is not None:
            with contextlib.suppress(RuntimeError):
                scope.reschedule(-1.0)

    def _request_break(self, generation: int) -> None:
        if generation == self._generation and not self._break_requested:
            self._break_requested = True
            self._connected = False
            self._next_reconnect_at = 0.0
            self._wake_event.set()

    async def _run_walk_cmd(self, client: Any, generation: int, cmd: _WalkCmd) -> None:
        deadline = Deadline.after(MCP_CONNECT_MS / 1000.0)
        obs = HttpObservation()
        token = ACTIVE_HTTP_OBS.set(obs)
        succeeded = False
        carried = self._carry(cmd.credential)
        # Consume the forced-due flag before starting; a forced walk then waits a floor for the next.
        if self._forced_due:
            self._forced_due = False
            self._last_forced_walk_at = _now()
        try:
            # A credential with no room in the carrier sends nothing, so no walk failed.
            if carried is None:
                return
            walked = await self._walk_client(client, deadline)
            try:
                snap = self._shelve(walked)
            except _ListsTooLargeError:
                cmd.too_large = True
                raise
            self._publish_snapshot(snap, walked)
            succeeded = True
        except asyncio.CancelledError:
            raise
        except _OwnerStoppedError:
            return
        except Exception as exc:
            self._last_walk_failed = True
            self._last_walk_attempt_at = _now()
            if not self._walk_failed_logged:
                self._walk_failed_logged = True
                _log.warning("mcp server %s: snapshot walk failed", self._name)
            refused = classify_credentialed_refusal(obs) if self._carrier is not None else None
            if self._refused_as_caller(obs):
                cmd.refused = True
                self._end_refused(generation)
            elif breaks_connection(exc, obs) or (refused is not None and refused.breaks_connection):
                self._request_break(generation)
        finally:
            self._uncarry(carried)
            obs.clear_body()
            ACTIVE_HTTP_OBS.reset(token)
            self._walking = False
            self._current_walk = None
            self._resolve_walk_waiters(succeeded)

    async def _run_read_cmd(self, client: Any, generation: int, cmd: _ReadCmd) -> None:
        sdk = require_mcp_sdk()
        obs = HttpObservation()
        token = ACTIVE_HTTP_OBS.set(obs)
        result: ResourceReadResult | None = None
        carried = self._carry(cmd.credential)
        try:
            if cmd.deadline.expired() or carried is None:
                raise TimeoutError
            async with asyncio.timeout(cmd.deadline.remaining()):
                raw = await client.read_resource(cmd.uri, cache_mode="bypass")
            result = decode_resource_reply(sdk, raw, self._resource_bytes)
            # A refused body answers fixed words and nothing of the reply, so it is searched nowhere.
            if result.error_kind is None and await self._echoes_in_read(raw, result):
                result = ResourceReadResult(error_kind=ErrorKind.backend_unavailable, detail=ECHO_READ_DETAIL)
        except asyncio.CancelledError:
            if not cmd.reply.done():
                cmd.reply.set_result(
                    ResourceReadResult(error_kind=ErrorKind.backend_unavailable, detail="the server is disconnected")
                )
            return
        except TimeoutError:
            result = ResourceReadResult(error_kind=ErrorKind.timeout, detail="the resource read timed out")
        except Exception as exc:
            refused = classify_credentialed_refusal(obs) if self._carrier is not None else None
            if self._refused_as_caller(obs) and cmd.credential is not None:
                result = ResourceReadResult(
                    error_kind=ErrorKind.permission_denied, detail=CALLER_REFUSED_DETAIL, credential_refused=True
                )
                self._end_refused(generation)
            elif refused is not None:
                result = ResourceReadResult(error_kind=refused.error_kind, detail=refused.detail)
                if refused.breaks_connection:
                    self._request_break(generation)
            elif isinstance(exc, sdk.InputRequiredRoundsExceededError):
                result = ResourceReadResult(error_kind=ErrorKind.unsupported, detail="the server asked for input")
            elif isinstance(exc, sdk.MCPError) and not breaks_connection_exc(exc) and not obs.is_session_expired():
                # Whole connection, server JSON-RPC error reply: mark the snapshot due, at most one walk a floor.
                self._forced_due = True
                result = ResourceReadResult(
                    error_kind=ErrorKind.backend_unavailable, detail="the server refused the read"
                )
            elif obs.frame_exceeded:
                result = ResourceReadResult(
                    error_kind=ErrorKind.budget_exhausted, detail="the server sent an event past the frame bound"
                )
                self._request_break(generation)
            elif obs.reply_undecoded or any(isinstance(leaf, ValidationError) for leaf in unwrap_exceptions(exc)):
                # The server answered, so the connection is whole, as it is for a call answered this way.
                result = ResourceReadResult(error_kind=ErrorKind.backend_unavailable, detail=UNREADABLE_REPLY_DETAIL)
            else:
                result = ResourceReadResult(
                    error_kind=ErrorKind.backend_unavailable, detail="the server could not be reached"
                )
                self._request_break(generation)
        finally:
            self._uncarry(carried)
            obs.clear_body()
            ACTIVE_HTTP_OBS.reset(token)
            if result is not None and not cmd.reply.done():
                cmd.reply.set_result(result)

    async def _run_call_cmd(self, client: Any, generation: int, cmd: _CallCmd) -> None:
        if cmd.cancelled or cmd.reply.done():
            return
        if self._stopped or not self._connected or self._break_requested or generation != self._generation:
            cmd.reply.set_result(
                _committed_unsent(
                    ErrorKind.backend_unavailable, 126, "the server is disconnected; the call was not sent"
                )
            )
            return
        if cmd.deadline.expired():
            cmd.reply.set_result(_committed_unsent(ErrorKind.timeout, 124, "the call timed out; the call was not sent"))
            return

        carried = self._carry(cmd.credential)
        if carried is None:
            cmd.reply.set_result(_committed_unsent(ErrorKind.timeout, 124, "the call timed out; the call was not sent"))
            return
        sdk = require_mcp_sdk()
        obs = HttpObservation(track_call_reply=True)
        token = ACTIVE_HTTP_OBS.set(obs)
        outcome: CallOutcome | None = None
        try:
            request = sdk.CallToolRequest(params=sdk.CallToolRequestParams(name=cmd.tool_name, arguments=cmd.arguments))
            # No await between setting entered and invoking session.send_request.
            cmd.entered = True
            raw = await client.session.send_request(request, sdk.call_tool_adapter)
            if isinstance(raw, sdk.InputRequiredResult):
                outcome = CallOutcome(
                    error_kind=ErrorKind.unsupported,
                    exit_code=126,
                    detail="the tool asked a question, and no answer can be carried yet",
                    settled=True,
                    claim_committed=True,
                )
            else:
                reply = extract_raw_tool_reply(sdk, raw)
                if await self._echoes_in_call(raw, reply):
                    outcome = _withheld(ECHO_CALL_DETAIL)
                else:
                    outcome = CallOutcome(reply=reply, settled=True, claim_committed=True)
        except asyncio.CancelledError:
            if not cmd.caller_cancelled and not cmd.timed_out and not cmd.reply.done():
                # A redirect the carrier stopped ended the transport, and so this task; the server answered it.
                refused = classify_credentialed_refusal(obs) if self._carrier is not None else None
                outcome = CallOutcome(
                    error_kind=ErrorKind.in_doubt if refused is None else refused.error_kind,
                    exit_code=1,
                    detail=IN_DOUBT_DETAIL if refused is None else refused.detail,
                    settled=refused is not None,
                    claim_committed=True,
                )
            return
        except Exception as exc:
            if self._refused_as_caller(obs) and cmd.credential is not None:
                self._end_refused(generation)
                outcome = CallOutcome(
                    error_kind=ErrorKind.permission_denied,
                    exit_code=126,
                    detail=CALLER_REFUSED_DETAIL,
                    credential_refused=True,
                )
                return
            classified_err = classify_call_error(sdk, exc, obs, credentialed=self._carrier is not None)
            if classified_err.breaks_connection:
                self._request_break(generation)
            if self._error_echoes(sdk, exc):
                outcome = _withheld(ECHO_CALL_DETAIL)
                return
            outcome = CallOutcome(
                error_kind=classified_err.error_kind,
                exit_code=classified_err.exit_code,
                detail=classified_err.detail,
                settled=classified_err.settled,
                claim_committed=True,
            )
        finally:
            self._uncarry(carried)
            obs.clear_body()
            ACTIVE_HTTP_OBS.reset(token)
            if outcome is not None and not cmd.reply.done():
                cmd.reply.set_result(outcome)

    async def _walk_client(self, client: Any, deadline: Deadline) -> _Walked:
        caps = client.server_capabilities
        total_bytes = 0
        min_ttl: int | None = None

        tools_raw: list[dict[str, Any]] = []
        resources_raw: list[dict[str, Any]] = []
        templates_raw: list[dict[str, Any]] = []
        prompts_raw: list[dict[str, Any]] = []
        tools_json: list[str] = []
        resources_json: list[str] = []
        templates_json: list[str] = []
        prompts_json: list[str] = []

        if caps.tools is not None:
            tools_raw, tools_json, total_bytes, min_ttl = await self._walk_one_list(
                client.list_tools, "tools", deadline, total_bytes, min_ttl
            )
        if caps.resources is not None:
            resources_raw, resources_json, total_bytes, min_ttl = await self._walk_one_list(
                client.list_resources, "resources", deadline, total_bytes, min_ttl
            )
            templates_raw, templates_json, total_bytes, min_ttl = await self._walk_one_list(
                client.list_resource_templates,
                "resource_templates",
                deadline,
                total_bytes,
                min_ttl,
                allow_method_not_found=True,
            )
        if caps.prompts is not None:
            prompts_raw, prompts_json, total_bytes, min_ttl = await self._walk_one_list(
                client.list_prompts, "prompts", deadline, total_bytes, min_ttl
            )

        taken_at = _now()
        effective_ttl = 0 if min_ttl is None else min_ttl
        large = total_bytes >= MCP_SNAPSHOT_OFFLOAD_BYTES
        lists_digest = ""
        if self._shelf is not None:
            hashing = partial(digest, [tools_raw, resources_raw, templates_raw, prompts_raw])
            lists_digest = await self._offloaded(hashing, deadline) if large else hashing()
            held = self._shelf.find(lists_digest)
            if held is not None:
                return _Walked(held, lists_digest, total_bytes, taken_at, effective_ttl)
        builder = partial(
            build_snapshot,
            server=self._name,
            tools=tools_raw,
            resources=resources_raw,
            templates=templates_raw,
            prompts=prompts_raw,
            taken_at=taken_at,
            min_ttl_ms=effective_ttl,
            previous=self._snapshot,
            uri_namer=self._uri_namer,
            descriptor_json=DescriptorJson(
                tools=tools_json, resources=resources_json, templates=templates_json, prompts=prompts_json
            ),
        )
        snap = await self._offloaded(builder, deadline) if large else builder()
        return _Walked(snap, lists_digest, total_bytes, taken_at, effective_ttl)

    async def _offloaded(self, work: Callable[[], _T], deadline: Deadline) -> _T:
        """Run *work* off the event loop under *deadline*."""
        if deadline.expired():
            raise TimeoutError
        async with asyncio.timeout(deadline.remaining()):
            return await call_offloaded(offload_pool(), work)

    def _shelve(self, walked: _Walked) -> ServerSnapshot:
        """The snapshot a walk publishes: its own, or the equal one the server's shelf holds; raises where none fits.

        An owner told to stop publishes nothing: its pool has let it go and released what it held.
        """
        if self._stopped:
            raise _OwnerStoppedError
        if self._shelf is None:
            return walked.snapshot
        shelved = self._shelf.publish(self, walked.digest, walked.snapshot, walked.size)
        if shelved is None:
            self._lists_too_large = True
            raise _ListsTooLargeError
        return shelved

    async def _walk_one_list(
        self,
        fetch: Callable[..., Any],
        field_name: str,
        deadline: Deadline,
        total_bytes: int,
        min_ttl: int | None,
        *,
        allow_method_not_found: bool = False,
    ) -> tuple[list[dict[str, Any]], list[str], int, int | None]:
        """Page one list to its end, adding its descriptors' compact-JSON bytes to ``total_bytes``.

        Each descriptor is dumped and serialised once, on the event loop beside the SDK's own
        parse of its page, because the byte bound must stop a walk before the next page is
        asked. The text is returned with the descriptors, in the same order, and the snapshot
        build reuses it, so no descriptor is serialised a second time on or off the loop.

        Each cursor seen is kept as a fixed-size digest, never as its text, so beyond its
        descriptors a walk holds a constant per page and the one cursor it sends next.
        """
        sdk = require_mcp_sdk()
        collected: list[dict[str, Any]] = []
        collected_json: list[str] = []
        seen_cursors: set[bytes] = set()
        cursor: str | None = None
        pages = 0

        while True:
            if deadline.expired():
                raise TimeoutError
            pages += 1
            if pages > MCP_LIST_PAGES:
                raise _WalkRejectedError("page limit exceeded")
            try:
                async with asyncio.timeout(deadline.remaining()):
                    page = await fetch(cursor=cursor, cache_mode="bypass")
            except sdk.MCPError as exc:
                error_data = getattr(exc, "error", None)
                if (
                    allow_method_not_found
                    and cursor is None
                    and getattr(error_data, "code", None) == CODE_METHOD_NOT_FOUND
                ):
                    return [], [], total_bytes, min_ttl
                raise

            raw_ttl = getattr(page, "ttl_ms", None)
            page_ttl = 0 if raw_ttl is None or raw_ttl < 0 else min(int(raw_ttl), MCP_MAX_TTL_MS)
            min_ttl = page_ttl if min_ttl is None else min(min_ttl, page_ttl)

            if self._carrier is not None and value_holds_credential(
                self._carrier.kept(), page.model_dump(mode="json", by_alias=True)
            ):
                warn_withheld(self._name)
                raise _WalkRejectedError("a page held a credential")
            items = getattr(page, field_name)
            next_cursor = getattr(page, "next_cursor", None)
            if next_cursor is not None:
                if not items:
                    raise _WalkRejectedError("non-last page added no entries")
                # A digest, not the cursor, so what a walk keeps a page is a constant a server cannot grow.
                cursor_digest = hashlib.sha256(next_cursor.encode("utf-8", "surrogatepass")).digest()
                if cursor_digest in seen_cursors:
                    raise _WalkRejectedError("repeated pagination cursor")
                seen_cursors.add(cursor_digest)

            for item in items:
                dumped = item.model_dump(exclude_none=True, by_alias=True, mode="json")
                encoded = compact_descriptor_json(dumped)
                total_bytes += len(encoded.encode("utf-8"))
                if total_bytes > self._catalogue_bytes:
                    raise _WalkRejectedError("catalogue byte limit exceeded")
                collected.append(dumped)
                collected_json.append(encoded)

            if next_cursor is None:
                return collected, collected_json, total_bytes, min_ttl
            cursor = next_cursor

    async def _echoes_in_call(self, raw: Any, reply: RawToolReply) -> bool:
        """Whether a call's reply holds a credential the carrier keeps, searched off the loop when large."""
        if self._carrier is None:
            return False
        search = partial(
            tool_reply_holds_credential,
            self._carrier.kept(),
            raw.model_dump(mode="json", by_alias=True),
            reply,
        )
        held = (
            await call_offloaded(offload_pool(), search)
            if _reply_size(reply) >= MCP_SNAPSHOT_OFFLOAD_BYTES
            else search()
        )
        if held:
            warn_withheld(self._name)
        return held

    async def _echoes_in_read(self, raw: Any, body: ResourceReadResult) -> bool:
        """Whether a read's reply holds a credential the carrier keeps, searched off the loop when large."""
        if self._carrier is None:
            return False
        search = partial(resource_reply_holds_credential, self._carrier.kept(), raw, body)
        large = (body.size_bytes or 0) >= MCP_SNAPSHOT_OFFLOAD_BYTES
        held = await call_offloaded(offload_pool(), search) if large else search()
        if held:
            warn_withheld(self._name)
        return held

    def _error_echoes(self, sdk: Any, exc: BaseException) -> bool:
        """Whether a JSON-RPC error raised into a call holds a credential the carrier keeps, its message or data."""
        if self._carrier is None or not isinstance(exc, sdk.MCPError):
            return False
        error_data = getattr(exc, "error", None)
        fields = [getattr(error_data, "message", None), getattr(error_data, "data", None)]
        if not value_holds_credential(self._carrier.kept(), fields):
            return False
        warn_withheld(self._name)
        return True

    def _publish_snapshot(self, snap: ServerSnapshot, walked: _Walked) -> None:
        self._snapshot = snap
        self._taken_at = walked.taken_at
        self._min_ttl_ms = walked.min_ttl_ms
        self._last_walk_failed = False
        self._walk_failed_logged = False
        self._last_walk_attempt_at = None
        self._forced_due = False
        if snap.dropped.any:
            _log.warning(
                "mcp server %s: omitted invalid entries (tools=%d, resources=%d, templates=%d, prompts=%d)",
                self._name,
                snap.dropped.tools,
                snap.dropped.resources,
                snap.dropped.templates,
                snap.dropped.prompts,
            )


def create_owner(
    name: str,
    target: ServerTarget,
    *,
    list_floor_ms: int = MCP_LIST_FLOOR_MS,
    catalogue_bytes: int = MCP_CATALOGUE_BYTES,
    resource_bytes: int = MCP_RESOURCE_BYTES,
    in_flight: int = MCP_IN_FLIGHT,
    acts_as_caller: bool = False,
    shelf: SnapshotShelf | None = None,
) -> ServerOwner:
    """Create a fresh :class:`ServerOwner` (no I/O until :meth:`ServerOwner.start`)."""
    return ServerOwner(
        name,
        target,
        list_floor_ms=list_floor_ms,
        catalogue_bytes=catalogue_bytes,
        resource_bytes=resource_bytes,
        in_flight=in_flight,
        acts_as_caller=acts_as_caller,
        shelf=shelf,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _now() -> float:
    """Read the shared ``vfs.deadline`` clock through :meth:`Deadline.after`."""
    instant = Deadline.after(0.0).at
    assert instant is not None
    return instant


def _all_cancelled(exc: BaseException) -> bool:
    """Whether every leaf of *exc* (or a nested exception group) is ``asyncio.CancelledError``."""
    return all(isinstance(leaf, asyncio.CancelledError) for leaf in unwrap_exceptions(exc))


def _withheld(detail: str) -> CallOutcome:
    """A call's reply withheld for an echo: the tool ran, the server answered, and the claim is settled."""
    return CallOutcome(
        error_kind=ErrorKind.backend_unavailable, exit_code=1, detail=detail, settled=True, claim_committed=True
    )


def _reply_size(reply: RawToolReply) -> int:
    """The characters of a call's text and byte blocks, which decide whether its search leaves the loop."""
    return sum(
        len(block.text) if isinstance(block, TextReplyBlock) else len(block.data_b64)
        for block in reply.blocks
        if isinstance(block, (TextReplyBlock, BytesReplyBlock))
    )


def _committed_unsent(kind: ErrorKind, exit_code: int, detail: str) -> CallOutcome:
    """Build a post-claim-commit refusal outcome whose request was not sent (or timed out)."""
    return CallOutcome(error_kind=kind, exit_code=exit_code, detail=detail, settled=False, claim_committed=True)


def _fail_disconnected_cmd(cmd: _ReadCmd | _CallCmd) -> None:
    """Resolve an unfinished read or call command when its connection drops or owner stops."""
    if cmd.reply.done():
        return
    if isinstance(cmd, _ReadCmd):
        cmd.reply.set_result(
            ResourceReadResult(error_kind=ErrorKind.backend_unavailable, detail="the server is disconnected")
        )
        return
    if cmd.caller_cancelled or cmd.timed_out:
        return
    if cmd.entered:
        cmd.reply.set_result(
            CallOutcome(
                error_kind=ErrorKind.in_doubt,
                exit_code=1,
                detail=IN_DOUBT_DETAIL,
                settled=False,
                claim_committed=True,
            )
        )
    else:
        cmd.reply.set_result(
            _committed_unsent(ErrorKind.backend_unavailable, 126, "the server is disconnected; the call was not sent")
        )


class _ClientLeave:
    """Hold one client's context so that leaving it takes at most ``_LEAVE_MS``.

    Before the client served, the leave is bounded by what is left of *connect_deadline* too, so a
    failed connection or first walk ends within ``MCP_CONNECT_MS``. The bound is a level-triggered
    cancel scope around the whole client, given its deadline as the leave starts, so every await of
    the leave is cancelled once it passes, a session DELETE the server holds included. An abandoned
    leave lets the exception that ended the client through, a cancellation from outside passes, and
    a child process is still reaped by the SDK's own shielded and bounded shutdown.
    """

    def __init__(self, name: str, deadline: Deadline) -> None:
        self._name = name
        self.connect_deadline: Deadline | None = deadline

    def budget(self) -> float:
        """Seconds the leave may take, read as it starts."""
        budget = _LEAVE_MS / 1000.0
        if self.connect_deadline is not None:
            remaining = self.connect_deadline.remaining()
            assert remaining is not None, "a connect deadline always has an instant"
            budget = min(budget, remaining)
        return budget

    @contextlib.asynccontextmanager
    async def around(self, inner: contextlib.AbstractAsyncContextManager[Any]) -> AsyncGenerator[Any, None]:
        """Enter *inner* and leave it within :meth:`budget`, abandoning a leave that overruns."""
        anyio = require_mcp_sdk().anyio
        ended_by: BaseException | None = None
        with anyio.CancelScope() as scope:
            async with inner as client:
                try:
                    yield client
                except BaseException as exc:
                    ended_by = exc
                    raise
                finally:
                    scope.deadline = anyio.current_time() + self.budget()
        if scope.cancelled_caught:
            _log.warning("mcp server %s: the client was left before its close finished", self._name)
            if ended_by is not None:
                raise ended_by


class _WalkRejectedError(Exception):
    """Raised internally when a server's list violates walk integrity or size bounds."""


class _ListsTooLargeError(Exception):
    """Raised internally when a walk's snapshot does not fit beside the server's other connections' snapshots."""


class _OwnerStoppedError(Exception):
    """Raised internally when a walk ends after its owner was told to stop, so it publishes nothing."""


class _Walked(NamedTuple):
    """What one walk read: its snapshot, the digest of its lists, their bytes, and its time and time to live."""

    snapshot: ServerSnapshot
    digest: str
    size: int
    taken_at: float
    min_ttl_ms: int


@dataclass(slots=True, eq=False)
class _WalkCmd:
    """Queued snapshot walk request, with the credential of the operation that started it, if any."""

    credential: Credential | None = None
    refused: bool = False
    too_large: bool = False


@dataclass(slots=True, eq=False)
class _ReadCmd:
    """Queued live resource read request."""

    uri: str
    deadline: Deadline
    reply: asyncio.Future[ResourceReadResult]
    task: asyncio.Task[None] | None = None
    cancelled: bool = False
    credential: Credential | None = None

    def cancel(self) -> None:
        self.cancelled = True
        if self.task is not None and not self.task.done():
            self.task.cancel()


@dataclass(slots=True, eq=False)
class _CallCmd:
    """Queued single-send ``tools/call`` request."""

    tool_name: str
    arguments: dict[str, Any]
    deadline: Deadline
    reply: asyncio.Future[CallOutcome]
    task: asyncio.Task[None] | None = None
    cancelled: bool = False
    entered: bool = False
    timed_out: bool = False
    caller_cancelled: bool = False
    credential: Credential | None = None

    def cancel(self) -> None:
        self.cancelled = True
        if self.task is not None and not self.task.done():
            self.task.cancel()


__all__ = [
    "CallOutcome",
    "HttpObservation",
    "HttpTarget",
    "ServerOwner",
    "ServerSource",
    "ServerTarget",
    "SnapshotFreshness",
    "StdioTarget",
    "ValidatedAddArgs",
    "build_http_transport",
    "create_owner",
    "frame_bytes_for",
    "open_mcp_client",
    "require_mcp_sdk",
    "resolve_server_target",
    "validate_add_mcp_args",
]
