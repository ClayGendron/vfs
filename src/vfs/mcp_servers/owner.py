"""Connection owner task, snapshot walks, live resource reads, and server lifecycle registry.

Each connected MCP server is owned by a single :class:`ServerOwner` task that
enters and leaves the MCP SDK ``Client`` in that same task for its whole life.
:class:`McpRegistry` owns the active, reserving, ending, and stranded server
tables under the kernel's mount lock.

This module is not public.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import deque
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any, Final, Protocol, runtime_checkable

from vfs.deadline import Deadline
from vfs.mcp_servers.snapshot import (
    MCP_CATALOGUE_BYTES,
    MCP_CONNECT_MS,
    MCP_IN_FLIGHT,
    MCP_LIST_FLOOR_MS,
    MCP_LIST_PAGES,
    MCP_MAX_TTL_MS,
    MCP_RESOURCE_BYTES,
    MCP_SNAPSHOT_OFFLOAD_BYTES,
    ResourceReadResult,
    ServerSnapshot,
    build_snapshot,
    descriptor_bytes,
    resource_id_of,
)
from vfs.mcp_servers.transport import (
    ACTIVE_HTTP_OBS,
    CODE_METHOD_NOT_FOUND,
    HttpObservation,
    HttpTarget,
    ServerTarget,
    StdioTarget,
    ValidatedAddArgs,
    breaks_connection,
    breaks_connection_exc,
    build_http_transport,
    classify_connect_error,
    decode_resource_reply,
    frame_bytes_for,
    open_mcp_client,
    require_mcp_sdk,
    resolve_server_target,
    validate_add_mcp_args,
)
from vfs.offload import call_offloaded, offload_pool
from vfs.results import ErrorKind

if TYPE_CHECKING:
    from collections.abc import Callable

_log: Final = logging.getLogger(__name__)

# Initial and maximum exponential reconnect backoff in milliseconds.
_BACKOFF_INITIAL_MS: Final = 250
_BACKOFF_MAX_MS: Final = 30_000


# ---------------------------------------------------------------------------
# ServerSource protocol, ServerOwner, factory, and McpRegistry
# ---------------------------------------------------------------------------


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
    """Single-task connection owner for one connected MCP server."""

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
    ) -> None:
        self._name = name
        self._target = target
        self._list_floor_ms = list_floor_ms
        self._catalogue_bytes = catalogue_bytes
        self._resource_bytes = resource_bytes
        self._in_flight = in_flight
        self._frame_bytes = frame_bytes_for(catalogue_bytes, resource_bytes)
        self._uri_namer = uri_namer

        self._snapshot: ServerSnapshot | None = None
        self._connected = False
        self._last_walk_failed = False
        self._walk_failed_logged = False
        self._last_walk_attempt_at: float | None = None
        self._forced_due = False
        self._walking = False
        self._reconnecting = False
        self._backoff_ms = _BACKOFF_INITIAL_MS
        self._next_reconnect_at = 0.0
        self._stopped = False
        self._break_requested = False
        self._generation = 0

        self._in_flight_sem = asyncio.Semaphore(in_flight)
        self._wake_event = asyncio.Event()
        self._reconnect_event = asyncio.Event()
        self._pending_cmds: deque[_WalkCmd | _ReadCmd] = deque()
        self._walk_waiters: list[asyncio.Future[bool]] = []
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
    def is_connected(self) -> bool:
        """Whether the owner currently holds a live, unbroken connection."""
        return self._connected

    @property
    def last_walk_failed(self) -> bool:
        """Whether the most recent snapshot walk failed."""
        return self._last_walk_failed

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
            await asyncio.shield(self._initial_ready)
        except asyncio.CancelledError:
            self.signal_stop()
            await self._join_unshielded()
            if self._initial_ready.done() and not self._initial_ready.cancelled():
                self._initial_ready.exception()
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

    async def stop(self, *, timeout: float) -> None:
        """Signal the owner to stop and join it within *timeout* seconds."""
        self.signal_stop()
        task = self._owner_task
        if task is None or task.done():
            return
        await asyncio.wait_for(asyncio.shield(task), timeout=timeout)

    def maybe_refresh(self) -> None:
        """Trigger a non-blocking walk or eligible reconnect if needed; never waits."""
        if self._stopped or self._snapshot is None:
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
        self._walking = True
        self._pending_cmds.append(_WalkCmd())
        self._wake_event.set()

    async def walk_now(self) -> bool:
        """Run or join one awaited walk on the current connection and return whether it published a new snapshot."""
        if self._stopped or not self._connected:
            return False
        loop = asyncio.get_running_loop()
        waiter: asyncio.Future[bool] = loop.create_future()
        self._walk_waiters.append(waiter)
        if not self._walking:
            self._walking = True
            self._pending_cmds.append(_WalkCmd())
            self._wake_event.set()
        return await waiter

    async def read_resource(self, uri: str, deadline: Deadline) -> ResourceReadResult:
        """Fetch *uri* from the server under *deadline*, occupying one of the server's ``in_flight`` places."""
        if self._stopped:
            return ResourceReadResult(error_kind=ErrorKind.backend_unavailable, detail="the server is disconnected")
        if deadline.expired():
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
            cmd = _ReadCmd(uri=uri, deadline=deadline, reply=reply)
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

    # -------------------------------------------------------------------
    # Internal owner loop and request helpers
    # -------------------------------------------------------------------

    async def _join_unshielded(self) -> None:
        task = self._owner_task
        if task is None or task.done():
            return
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await asyncio.shield(task)

    def _snapshot_is_due(self, now: float) -> bool:
        assert self._snapshot is not None
        if self._forced_due:
            return True
        if self._last_walk_attempt_at is not None and (now - self._last_walk_attempt_at) < (
            self._list_floor_ms / 1000.0
        ):
            return False
        effective_ms = max(self._list_floor_ms, self._snapshot.min_ttl_ms)
        return (now - self._snapshot.taken_at) >= (effective_ms / 1000.0)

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
        initial = True
        try:
            while not self._stopped:
                self._generation += 1
                gen = self._generation
                self._break_requested = False
                connect_deadline = Deadline.after(MCP_CONNECT_MS / 1000.0)
                try:
                    async with contextlib.AsyncExitStack() as stack:
                        client = await self._connect_and_walk_initial(stack, connect_deadline, initial=initial)
                        if client is None:
                            if initial:
                                return
                            # Reconnect failed; wait for next lazy trigger.
                            await self._wait_for_reconnect_trigger()
                            continue

                        initial = False
                        await self._serve_connected(client, gen)
                finally:
                    self._connected = False
                    self._walking = False

                if self._stopped:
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
        try:
            async with scope:
                client = await stack.enter_async_context(open_mcp_client(self._target, frame_bytes=self._frame_bytes))
                phase = "walk"
                snap = await self._walk_client(client, deadline)
        except BaseException as exc:
            self._active_connect_scope = None
            if self._stopped or isinstance(exc, asyncio.CancelledError):
                if self._initial_ready is not None and not self._initial_ready.done():
                    if self._stopped:
                        self._initial_ready.set_exception(RuntimeError("MCP server owner stopped"))
                    else:
                        self._initial_ready.cancel()
                if isinstance(exc, asyncio.CancelledError) and not self._stopped:
                    raise
                return None
            if initial:
                err = classify_connect_error(self._name, self._target, phase, exc)
                if self._initial_ready is not None and not self._initial_ready.done():
                    self._initial_ready.set_exception(err)
                return None
            # Reconnect failure: advance exponential backoff.
            now = _now()
            self._next_reconnect_at = now + (self._backoff_ms / 1000.0)
            self._backoff_ms = min(self._backoff_ms * 2, _BACKOFF_MAX_MS)
            self._reconnecting = False
            if self._reconnect_waiter is not None and not self._reconnect_waiter.done():
                self._reconnect_waiter.set_result(False)
            return None
        finally:
            self._active_connect_scope = None
            ACTIVE_HTTP_OBS.reset(token)

        self._publish_snapshot(snap)
        self._connected = True
        self._backoff_ms = _BACKOFF_INITIAL_MS
        self._next_reconnect_at = 0.0
        self._reconnecting = False
        if initial and self._initial_ready is not None and not self._initial_ready.done():
            self._initial_ready.set_result(None)
        if self._reconnect_waiter is not None and not self._reconnect_waiter.done():
            self._reconnect_waiter.set_result(True)
        return client

    async def _serve_connected(self, client: Any, generation: int) -> None:
        subtasks: set[asyncio.Task[None]] = set()
        try:
            while not self._stopped and not self._break_requested:
                while self._pending_cmds:
                    cmd = self._pending_cmds.popleft()
                    if isinstance(cmd, _WalkCmd):
                        task = asyncio.create_task(self._run_walk_cmd(client, generation))
                        subtasks.add(task)
                        task.add_done_callback(subtasks.discard)
                    else:
                        if cmd.cancelled or cmd.reply.done():
                            continue
                        task = asyncio.create_task(self._run_read_cmd(client, generation, cmd))
                        cmd.task = task
                        subtasks.add(task)
                        task.add_done_callback(subtasks.discard)
                self._wake_event.clear()
                await self._wake_event.wait()
        finally:
            for task in list(subtasks):
                task.cancel()
            if subtasks:
                await asyncio.gather(*subtasks, return_exceptions=True)
            self._fail_pending_cmds()

    def _fail_pending_cmds(self) -> None:
        while self._pending_cmds:
            cmd = self._pending_cmds.popleft()
            if isinstance(cmd, _ReadCmd) and not cmd.reply.done():
                cmd.reply.set_result(
                    ResourceReadResult(error_kind=ErrorKind.backend_unavailable, detail="the server is disconnected")
                )
        self._resolve_walk_waiters(False)

    def _resolve_walk_waiters(self, succeeded: bool) -> None:
        waiters = self._walk_waiters
        self._walk_waiters = []
        for waiter in waiters:
            if not waiter.done():
                waiter.set_result(succeeded)

    def _request_break(self, generation: int) -> None:
        if generation == self._generation and not self._break_requested:
            self._break_requested = True
            self._connected = False
            self._next_reconnect_at = 0.0
            self._wake_event.set()

    async def _run_walk_cmd(self, client: Any, generation: int) -> None:
        deadline = Deadline.after(MCP_CONNECT_MS / 1000.0)
        obs = HttpObservation()
        token = ACTIVE_HTTP_OBS.set(obs)
        succeeded = False
        # Consume the forced-due flag before starting so a failed walk obeys list_floor_ms.
        self._forced_due = False
        try:
            snap = await self._walk_client(client, deadline)
            self._publish_snapshot(snap)
            succeeded = True
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._last_walk_failed = True
            self._last_walk_attempt_at = _now()
            if not self._walk_failed_logged:
                self._walk_failed_logged = True
                _log.warning("mcp server %s: snapshot walk failed", self._name)
            if breaks_connection(exc, obs):
                self._request_break(generation)
        finally:
            ACTIVE_HTTP_OBS.reset(token)
            self._walking = False
            self._resolve_walk_waiters(succeeded)

    async def _run_read_cmd(self, client: Any, generation: int, cmd: _ReadCmd) -> None:
        sdk = require_mcp_sdk()
        obs = HttpObservation()
        token = ACTIVE_HTTP_OBS.set(obs)
        result: ResourceReadResult | None = None
        try:
            if cmd.deadline.expired():
                raise TimeoutError
            async with asyncio.timeout(cmd.deadline.remaining()):
                raw = await client.read_resource(cmd.uri, cache_mode="bypass")
            result = decode_resource_reply(sdk, raw, self._resource_bytes)
        except asyncio.CancelledError:
            if not cmd.reply.done():
                cmd.reply.set_result(
                    ResourceReadResult(error_kind=ErrorKind.backend_unavailable, detail="the server is disconnected")
                )
            return
        except TimeoutError:
            result = ResourceReadResult(error_kind=ErrorKind.timeout, detail="the resource read timed out")
        except Exception as exc:
            if isinstance(exc, sdk.InputRequiredRoundsExceededError):
                result = ResourceReadResult(error_kind=ErrorKind.unsupported, detail="the server asked for input")
            elif isinstance(exc, sdk.MCPError) and not breaks_connection_exc(exc) and not obs.session_expired:
                # Whole connection, server JSON-RPC error reply: mark snapshot due for next read.
                self._forced_due = True
                self._last_walk_attempt_at = None
                result = ResourceReadResult(
                    error_kind=ErrorKind.backend_unavailable, detail="the server refused the read"
                )
            elif obs.frame_exceeded:
                result = ResourceReadResult(
                    error_kind=ErrorKind.budget_exhausted, detail="the server sent an event past the frame bound"
                )
                self._request_break(generation)
            else:
                result = ResourceReadResult(
                    error_kind=ErrorKind.backend_unavailable, detail="the server could not be reached"
                )
                self._request_break(generation)
        finally:
            ACTIVE_HTTP_OBS.reset(token)
            if result is not None and not cmd.reply.done():
                cmd.reply.set_result(result)

    async def _walk_client(self, client: Any, deadline: Deadline) -> ServerSnapshot:
        caps = client.server_capabilities
        total_bytes = 0
        min_ttl: int | None = None

        tools_raw: list[dict[str, Any]] = []
        resources_raw: list[dict[str, Any]] = []
        templates_raw: list[dict[str, Any]] = []
        prompts_raw: list[dict[str, Any]] = []

        if caps.tools is not None:
            tools_raw, total_bytes, min_ttl = await self._walk_one_list(
                client.list_tools, "tools", deadline, total_bytes, min_ttl
            )
        if caps.resources is not None:
            resources_raw, total_bytes, min_ttl = await self._walk_one_list(
                client.list_resources, "resources", deadline, total_bytes, min_ttl
            )
            templates_raw, total_bytes, min_ttl = await self._walk_one_list(
                client.list_resource_templates,
                "resource_templates",
                deadline,
                total_bytes,
                min_ttl,
                allow_method_not_found=True,
            )
        if caps.prompts is not None:
            prompts_raw, total_bytes, min_ttl = await self._walk_one_list(
                client.list_prompts, "prompts", deadline, total_bytes, min_ttl
            )

        taken_at = _now()
        effective_ttl = 0 if min_ttl is None else min_ttl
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
        )
        if total_bytes >= MCP_SNAPSHOT_OFFLOAD_BYTES:
            if deadline.expired():
                raise TimeoutError
            async with asyncio.timeout(deadline.remaining()):
                return await call_offloaded(offload_pool(), builder)
        return builder()

    async def _walk_one_list(
        self,
        fetch: Callable[..., Any],
        field_name: str,
        deadline: Deadline,
        total_bytes: int,
        min_ttl: int | None,
        *,
        allow_method_not_found: bool = False,
    ) -> tuple[list[dict[str, Any]], int, int | None]:
        sdk = require_mcp_sdk()
        collected: list[dict[str, Any]] = []
        seen_cursors: set[str] = set()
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
                    return [], total_bytes, min_ttl
                raise

            raw_ttl = getattr(page, "ttl_ms", None)
            page_ttl = 0 if raw_ttl is None or raw_ttl < 0 else min(int(raw_ttl), MCP_MAX_TTL_MS)
            min_ttl = page_ttl if min_ttl is None else min(min_ttl, page_ttl)

            items = getattr(page, field_name)
            next_cursor = getattr(page, "next_cursor", None)
            if next_cursor is not None:
                if not items:
                    raise _WalkRejectedError("non-last page added no entries")
                if next_cursor in seen_cursors or next_cursor == cursor:
                    raise _WalkRejectedError("repeated pagination cursor")
                seen_cursors.add(next_cursor)

            for item in items:
                dumped = item.model_dump(exclude_none=True, by_alias=True, mode="json")
                total_bytes += descriptor_bytes(dumped)
                if total_bytes > self._catalogue_bytes:
                    raise _WalkRejectedError("catalogue byte limit exceeded")
                collected.append(dumped)

            if next_cursor is None:
                return collected, total_bytes, min_ttl
            cursor = next_cursor

    def _publish_snapshot(self, snap: ServerSnapshot) -> None:
        self._snapshot = snap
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
) -> ServerOwner:
    """Create a fresh :class:`ServerOwner` (no I/O until :meth:`ServerOwner.start`)."""
    return ServerOwner(
        name,
        target,
        list_floor_ms=list_floor_ms,
        catalogue_bytes=catalogue_bytes,
        resource_bytes=resource_bytes,
        in_flight=in_flight,
    )


class McpRegistry:
    """Lifecycle table for a kernel's connected, reserving, ending, and stranded MCP servers."""

    def __init__(self) -> None:
        self._servers: dict[str, ServerOwner] = {}
        self._reserving: dict[str, ServerOwner] = {}
        self._ending: dict[str, ServerOwner] = {}
        self._stranded: dict[int, ServerOwner] = {}

    @property
    def servers(self) -> dict[str, ServerOwner]:
        """Mapping of currently published server names to their owners."""
        return self._servers

    @property
    def ending(self) -> dict[str, ServerOwner]:
        """Mapping of server names currently completing teardown."""
        return self._ending

    def names(self) -> tuple[str, ...]:
        """Return published server names in sorted order."""
        return tuple(sorted(self._servers))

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
    ) -> None:
        """Reserve *name*, connect and walk outside *lock*, and publish into :attr:`servers`."""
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
        )
        require_mcp_sdk()
        target = resolve_server_target(validated)

        async with lock:
            if not is_open():
                msg = "Cannot add MCP server: filesystem is closed"
                raise ValueError(msg)
            if name in self._servers or name in self._reserving or name in self._ending:
                msg = f"MCP server {name!r} is already connected or in transition"
                raise ValueError(msg)
            owner = create_owner(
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
        except BaseException:
            async with lock:
                closed_meanwhile = not is_open() or self._reserving.get(name) is not owner
                if self._reserving.get(name) is owner:
                    del self._reserving[name]
            if closed_meanwhile:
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
        """Withdraw *name* under *lock* and close its owner within *close_timeout*."""
        if not isinstance(name, str):
            msg = f"remove_mcp expects a server name str, got {type(name).__name__}"
            raise TypeError(msg)
        async with lock:
            if not is_open():
                msg = "Cannot remove MCP server: filesystem is closed"
                raise ValueError(msg)
            owner = self._servers.pop(name, None)
            if owner is None:
                msg = f"MCP server {name!r} is not connected"
                raise ValueError(msg)
            self._ending[name] = owner

        def _cleanup_ending(_done: asyncio.Task[None]) -> None:
            if self._ending.get(name) is owner:
                del self._ending[name]
            self._stranded.pop(id(owner), None)

        try:
            await owner.stop(timeout=close_timeout)
        except BaseException:
            async with lock:
                if not owner.is_done:
                    self._stranded[id(owner)] = owner
                    owner.add_done_callback(_cleanup_ending)
                else:
                    if self._ending.get(name) is owner:
                        del self._ending[name]
                    self._stranded.pop(id(owner), None)
            raise
        else:
            async with lock:
                if self._ending.get(name) is owner:
                    del self._ending[name]

    def drain_for_close(self) -> dict[int, ServerOwner]:
        """Take ownership of all active, reserving, ending, and stranded servers under the mount lock."""
        targets: dict[int, ServerOwner] = dict(self._stranded)
        for owner in (*self._servers.values(), *self._reserving.values(), *self._ending.values()):
            targets.setdefault(id(owner), owner)
        self._servers.clear()
        self._reserving.clear()
        self._ending.clear()
        self._stranded = dict(targets)
        return targets

    def mark_closed(self, owner_id: int) -> None:
        """Remove a stopped server from the stranded close table."""
        self._stranded.pop(owner_id, None)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _now() -> float:
    """Read the shared ``vfs.deadline`` clock through :meth:`Deadline.after`."""
    instant = Deadline.after(0.0).at
    assert instant is not None
    return instant


class _WalkRejectedError(Exception):
    """Raised internally when a server's list violates walk integrity or size bounds."""


@dataclass(slots=True)
class _WalkCmd:
    """Queued snapshot walk request."""


@dataclass(slots=True)
class _ReadCmd:
    """Queued live resource read request."""

    uri: str
    deadline: Deadline
    reply: asyncio.Future[ResourceReadResult]
    task: asyncio.Task[None] | None = None
    cancelled: bool = False

    def cancel(self) -> None:
        self.cancelled = True
        if self.task is not None and not self.task.done():
            self.task.cancel()


__all__ = [
    "HttpObservation",
    "HttpTarget",
    "McpRegistry",
    "ServerOwner",
    "ServerSource",
    "ServerTarget",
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
