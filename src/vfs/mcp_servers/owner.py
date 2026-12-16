"""Connection owner task, SDK client construction, snapshot walks, and live resource reads.

Each connected MCP server is owned by a single :class:`ServerOwner` task that
enters and leaves the MCP SDK ``Client`` in that same task for its whole life.
All optional SDK imports happen lazily through :func:`~vfs.rendering.seam.load_library`
so file systems that connect no MCP servers never import ``mcp`` or ``httpx2``.

Standing memory profile: over Streamable HTTP, streamed SSE events are bounded
by ``max_sse_event_size`` (``MCP_FRAME_BYTES`` or ``ceil(4/3 * max_bound) + 1 MiB``
when the host raises ``catalogue_bytes`` or ``resource_bytes``); plain JSON HTTP
replies and stdio child lines are read whole on the event loop by the SDK before
vfs applies its descriptor and resource byte bounds. Future direction: a bounded
transport reader that stops at the ceiling before buffering the full reply.

This module is not public.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import contextvars
import logging
import os
import shutil
from collections import deque
from dataclasses import dataclass
from functools import partial
from pathlib import Path as FsPath
from typing import TYPE_CHECKING, Any, Final, Protocol, runtime_checkable
from urllib.parse import urlsplit

from vfs.deadline import Deadline
from vfs.mcp_servers.snapshot import (
    MCP_CATALOGUE_BYTES,
    MCP_CONNECT_MS,
    MCP_FRAME_BYTES,
    MCP_IN_FLIGHT,
    MCP_LIST_FLOOR_MS,
    MCP_LIST_PAGES,
    MCP_MAX_TTL_MS,
    MCP_RESOURCE_BYTES,
    MCP_SERVER_NAME_RE,
    MCP_SNAPSHOT_OFFLOAD_BYTES,
    ResourceReadResult,
    ServerSnapshot,
    build_snapshot,
    descriptor_bytes,
    resource_id_of,
)
from vfs.offload import call_offloaded, offload_pool
from vfs.rendering.seam import load_library
from vfs.results import ErrorKind

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator, Callable

_log: Final = logging.getLogger(__name__)

# JSON-RPC error codes checked structurally (never by reading SDK error messages).
_CODE_CONNECTION_CLOSED: Final = -32000
_CODE_METHOD_NOT_FOUND: Final = -32601
_CODE_UNSUPPORTED_PROTOCOL: Final = -32022

# Initial and maximum exponential reconnect backoff in milliseconds.
_BACKOFF_INITIAL_MS: Final = 250
_BACKOFF_MAX_MS: Final = 30_000


@dataclass(frozen=True, slots=True)
class HttpTarget:
    """Validated Streamable HTTP endpoint for a connected MCP server."""

    url: str


@dataclass(frozen=True, slots=True)
class StdioTarget:
    """Validated and resolved child-process command for a connected MCP server."""

    command: str
    args: tuple[str, ...]


ServerTarget = HttpTarget | StdioTarget


@dataclass(frozen=True, slots=True)
class ValidatedAddArgs:
    """Pre-checked arguments of ``add_mcp`` before optional SDK loading or executable lookup."""

    name: str
    raw_url: str | None
    raw_command: tuple[str, ...] | None
    list_floor_ms: int
    catalogue_bytes: int
    resource_bytes: int
    in_flight: int


@runtime_checkable
class ServerSource(Protocol):
    """Minimal read/refresh interface consumed by ``directory.py`` (enabling SDK-free test doubles)."""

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


@dataclass(slots=True)
class HttpObservation:
    """Per-request HTTP transport facts recorded without inspecting SDK exception text."""

    status_code: int | None = None
    content_type: str = ""
    had_session_id: bool = False
    session_expired: bool = False
    frame_exceeded: bool = False


_ACTIVE_HTTP_OBS: Final[contextvars.ContextVar[HttpObservation | None]] = contextvars.ContextVar(
    "vfs_mcp_http_obs", default=None
)


def validate_add_mcp_args(
    name: Any,
    server: Any,
    *,
    list_floor_ms: Any = None,
    catalogue_bytes: Any = None,
    resource_bytes: Any = None,
    in_flight: Any = None,
) -> ValidatedAddArgs:
    """Validate the pure argument shapes and bounds for ``add_mcp`` without I/O or SDK imports."""
    if not isinstance(name, str):
        msg = f"add_mcp server name must be a str, got {type(name).__name__}"
        raise TypeError(msg)
    if MCP_SERVER_NAME_RE.fullmatch(name) is None:
        msg = f"invalid MCP server name {name!r}: must match [A-Za-z0-9_][A-Za-z0-9._-]{{0,63}}"
        raise ValueError(msg)

    floor = _check_bound("list_floor_ms", list_floor_ms, default=MCP_LIST_FLOOR_MS, minimum=0)
    cat_bytes = _check_bound("catalogue_bytes", catalogue_bytes, default=MCP_CATALOGUE_BYTES, minimum=1)
    res_bytes = _check_bound("resource_bytes", resource_bytes, default=MCP_RESOURCE_BYTES, minimum=1)
    places = _check_bound("in_flight", in_flight, default=MCP_IN_FLIGHT, minimum=1)

    if isinstance(server, str):
        _validate_http_url(server)
        return ValidatedAddArgs(
            name=name,
            raw_url=server,
            raw_command=None,
            list_floor_ms=floor,
            catalogue_bytes=cat_bytes,
            resource_bytes=res_bytes,
            in_flight=places,
        )
    if isinstance(server, (list, tuple)):
        if not server:
            msg = "add_mcp server command must not be empty"
            raise ValueError(msg)
        words: list[str] = []
        for item in server:
            if not isinstance(item, str):
                msg = f"add_mcp server command entries must be str, got {type(item).__name__}"
                raise TypeError(msg)
            if "\x00" in item:
                msg = "add_mcp server command entries must not contain NUL bytes"
                raise ValueError(msg)
            words.append(item)
        if not words[0]:
            msg = "add_mcp server command executable must not be empty"
            raise ValueError(msg)
        return ValidatedAddArgs(
            name=name,
            raw_url=None,
            raw_command=tuple(words),
            list_floor_ms=floor,
            catalogue_bytes=cat_bytes,
            resource_bytes=res_bytes,
            in_flight=places,
        )
    msg = f"add_mcp server must be an HTTP(S) URL str or a list/tuple of command words, got {type(server).__name__}"
    raise TypeError(msg)


def require_mcp_sdk() -> _SdkModules:
    """Load the optional ``mcp`` and ``httpx2`` packages via ``load_library`` or raise ``ImportError``."""
    mcp_mod = load_library("mcp")
    httpx_mod = load_library("httpx2")
    if mcp_mod is None or httpx_mod is None:
        msg = "connecting an MCP server requires the mcp extra: pip install 'vfs-py[mcp]'"
        raise ImportError(msg)
    client_mod = load_library("mcp.client.client")
    http_mod = load_library("mcp.client.streamable_http")
    stdio_mod = load_library("mcp.client.stdio")
    types_mod = load_library("mcp.types")
    exc_mod = load_library("mcp.shared.exceptions")
    httpx_utils = load_library("mcp.shared._httpx_utils")
    if (
        client_mod is None
        or http_mod is None
        or stdio_mod is None
        or types_mod is None
        or exc_mod is None
        or httpx_utils is None
    ):  # pragma: no cover - broken partial install
        msg = "connecting an MCP server requires the mcp extra: pip install 'vfs-py[mcp]'"
        raise ImportError(msg)
    return _SdkModules(
        mcp=mcp_mod,
        httpx2=httpx_mod,
        Client=client_mod.Client,
        InputRequiredRoundsExceededError=mcp_mod.InputRequiredRoundsExceededError,
        MCPError=exc_mod.MCPError,
        StdioServerParameters=stdio_mod.StdioServerParameters,
        stdio_client=stdio_mod.stdio_client,
        streamable_http_client=http_mod.streamable_http_client,
        create_mcp_http_client=httpx_utils.create_mcp_http_client,
        TextResourceContents=types_mod.TextResourceContents,
        BlobResourceContents=types_mod.BlobResourceContents,
    )


def resolve_server_target(validated: ValidatedAddArgs) -> ServerTarget:
    """Resolve a validated URL or command into an immutable :data:`ServerTarget` (calling ``shutil.which`` once)."""
    if validated.raw_url is not None:
        return HttpTarget(url=validated.raw_url)
    assert validated.raw_command is not None
    exe = validated.raw_command[0]
    found = shutil.which(exe)
    if found is None:
        msg = f"add_mcp server command not found: {exe!r}"
        raise ValueError(msg)
    return StdioTarget(command=os.path.normpath(FsPath(found).absolute()), args=validated.raw_command[1:])


def frame_bytes_for(catalogue_bytes: int, resource_bytes: int) -> int:
    """Compute the HTTP SSE event size ceiling for a server's configured bounds."""
    largest = max(catalogue_bytes, resource_bytes)
    if largest <= max(MCP_CATALOGUE_BYTES, MCP_RESOURCE_BYTES):
        return MCP_FRAME_BYTES
    return max(MCP_FRAME_BYTES, (largest * 4 + 2) // 3 + 1_048_576)


def build_http_transport() -> Any:
    """Build the underlying ``httpx2.AsyncHTTPTransport`` for Streamable HTTP connections."""
    sdk = require_mcp_sdk()
    return sdk.httpx2.AsyncHTTPTransport()


@contextlib.asynccontextmanager
async def open_mcp_client(
    target: ServerTarget,
    *,
    frame_bytes: int,
) -> AsyncGenerator[Any, None]:
    """Open and yield one MCP SDK ``Client`` with no cache, no callbacks, and bounded SSE frames."""
    sdk = require_mcp_sdk()
    if isinstance(target, HttpTarget):
        inner = build_http_transport()
        observed = _make_observed_transport(sdk.httpx2, inner, frame_bytes)
        timeout = sdk.httpx2.Timeout(30.0, read=300.0)
        http_client = sdk.httpx2.AsyncClient(transport=observed, timeout=timeout)
        async with http_client:
            transport = sdk.streamable_http_client(
                target.url,
                http_client=http_client,
                max_sse_event_size=frame_bytes,
            )
            async with sdk.Client(transport, cache=None, input_required_max_rounds=0) as client:
                yield client
        return

    params = sdk.StdioServerParameters(command=target.command, args=list(target.args))
    async with sdk.Client(params, cache=None, input_required_max_rounds=0) as client:
        yield client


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
        self._pending_cmds.append(_WalkCmd(waiter=None))
        self._wake_event.set()

    async def walk_now(self) -> bool:
        """Run one awaited walk on the current connection and return whether it published a new snapshot."""
        if self._stopped or not self._connected:
            return False
        loop = asyncio.get_running_loop()
        waiter: asyncio.Future[bool] = loop.create_future()
        self._walking = True
        self._pending_cmds.append(_WalkCmd(waiter=waiter))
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
        with contextlib.suppress(BaseException):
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
        token = _ACTIVE_HTTP_OBS.set(obs)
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
                err = _classify_connect_error(self._name, self._target, phase, exc)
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
            _ACTIVE_HTTP_OBS.reset(token)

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
                        task = asyncio.create_task(self._run_walk_cmd(client, generation, cmd))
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
            if isinstance(cmd, _WalkCmd):
                if cmd.waiter is not None and not cmd.waiter.done():
                    cmd.waiter.set_result(False)
            elif not cmd.reply.done():
                cmd.reply.set_result(
                    ResourceReadResult(error_kind=ErrorKind.backend_unavailable, detail="the server is disconnected")
                )

    def _request_break(self, generation: int) -> None:
        if generation == self._generation and not self._break_requested:
            self._break_requested = True
            self._connected = False
            self._next_reconnect_at = 0.0
            self._wake_event.set()

    async def _run_walk_cmd(self, client: Any, generation: int, cmd: _WalkCmd) -> None:
        deadline = Deadline.after(MCP_CONNECT_MS / 1000.0)
        obs = HttpObservation()
        token = _ACTIVE_HTTP_OBS.set(obs)
        succeeded = False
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
            if _breaks_connection(exc, obs):
                self._request_break(generation)
        finally:
            _ACTIVE_HTTP_OBS.reset(token)
            self._walking = False
            if cmd.waiter is not None and not cmd.waiter.done():
                cmd.waiter.set_result(succeeded)

    async def _run_read_cmd(self, client: Any, generation: int, cmd: _ReadCmd) -> None:
        sdk = require_mcp_sdk()
        obs = HttpObservation()
        token = _ACTIVE_HTTP_OBS.set(obs)
        result: ResourceReadResult | None = None
        try:
            if cmd.deadline.expired():
                raise TimeoutError
            async with asyncio.timeout(cmd.deadline.remaining()):
                raw = await client.read_resource(cmd.uri, cache_mode="bypass")
            result = _decode_resource_reply(sdk, raw, self._resource_bytes)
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
            elif obs.frame_exceeded:
                result = ResourceReadResult(
                    error_kind=ErrorKind.budget_exhausted, detail="the server sent an event past the frame bound"
                )
                self._request_break(generation)
            elif _breaks_connection(exc, obs):
                result = ResourceReadResult(
                    error_kind=ErrorKind.backend_unavailable, detail="the server could not be reached"
                )
                self._request_break(generation)
            elif isinstance(exc, sdk.MCPError):
                # Whole connection, server error reply: mark snapshot due for next read.
                self._forced_due = True
                self._last_walk_attempt_at = None
                result = ResourceReadResult(
                    error_kind=ErrorKind.backend_unavailable, detail="the server refused the read"
                )
            else:
                result = ResourceReadResult(
                    error_kind=ErrorKind.backend_unavailable, detail="the server could not be reached"
                )
                self._request_break(generation)
        finally:
            _ACTIVE_HTTP_OBS.reset(token)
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
                    and getattr(error_data, "code", None) == _CODE_METHOD_NOT_FOUND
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


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _now() -> float:
    """Read the shared ``vfs.deadline`` clock through :meth:`Deadline.after`."""
    instant = Deadline.after(0.0).at
    assert instant is not None
    return instant


@dataclass(frozen=True, slots=True)
class _SdkModules:
    """Lazily imported MCP SDK symbols."""

    mcp: Any
    httpx2: Any
    Client: Any
    InputRequiredRoundsExceededError: type[Exception]
    MCPError: type[Exception]
    StdioServerParameters: Any
    stdio_client: Any
    streamable_http_client: Any
    create_mcp_http_client: Any
    TextResourceContents: type[Any]
    BlobResourceContents: type[Any]


class _WalkRejectedError(Exception):
    """Raised internally when a server's list violates walk integrity or size bounds."""


@dataclass(slots=True)
class _WalkCmd:
    """Queued snapshot walk request."""

    waiter: asyncio.Future[bool] | None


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


def _check_bound(label: str, value: Any, *, default: int, minimum: int) -> int:
    """Validate an optional integer bound keyword (rejecting booleans and out-of-range values)."""
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        msg = f"add_mcp {label} must be an int or None, got {type(value).__name__}"
        raise TypeError(msg)
    if value < minimum:
        msg = f"add_mcp {label} must be >= {minimum}, got {value}"
        raise ValueError(msg)
    return value


def _validate_http_url(url: str) -> None:
    """Validate that *url* is an http/https URL with a host and no userinfo, fragment, or controls."""
    if not url or "#" in url or any(ord(ch) <= 0x20 or ord(ch) == 0x7F for ch in url):
        msg = "add_mcp server URL must be an http or https URL with a host and no fragment or controls"
        raise ValueError(msg)
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https"):
        msg = "add_mcp server URL must use the http or https scheme"
        raise ValueError(msg)
    if "@" in parsed.netloc or parsed.username is not None or parsed.password is not None:
        msg = "add_mcp server URL must not include userinfo or credentials"
        raise ValueError(msg)
    if not parsed.hostname:
        msg = "add_mcp server URL must include a host"
        raise ValueError(msg)
    try:
        _ = parsed.port
    except ValueError:
        msg = "add_mcp server URL has an invalid port"
        raise ValueError(msg) from None


def _make_observed_transport(
    httpx_mod: Any,
    inner: Any,
    max_sse_event_size: int,
) -> Any:
    """Wrap *inner* ``httpx2.AsyncBaseTransport`` to record session 404s and SSE frame breaches."""

    class _ObservedSseStream(httpx_mod.AsyncByteStream):
        def __init__(self, stream: Any, obs: HttpObservation) -> None:
            self._stream = stream
            self._obs = obs

        async def __aiter__(self) -> AsyncIterator[bytes]:
            event_bytes = 0
            line_bytes = 0
            prev_cr = False
            async for chunk in self._stream:
                for b in chunk:
                    if b in (0x0A, 0x0D):
                        if b == 0x0A and prev_cr:
                            prev_cr = False
                            continue
                        prev_cr = b == 0x0D
                        if line_bytes == 0:
                            event_bytes = 0
                        else:
                            event_bytes += line_bytes
                            line_bytes = 0
                    else:
                        prev_cr = False
                        line_bytes += 1
                    if event_bytes + line_bytes > max_sse_event_size:
                        self._obs.frame_exceeded = True
                yield chunk

        async def aclose(self) -> None:
            await self._stream.aclose()

    class _ObservedTransport(httpx_mod.AsyncBaseTransport):
        async def handle_async_request(self, request: Any) -> Any:
            response = await inner.handle_async_request(request)
            if request.method == "POST":
                obs = _ACTIVE_HTTP_OBS.get() or HttpObservation()
                had_session = request.headers.get("mcp-session-id") is not None
                ct = response.headers.get("content-type", "").lower()
                obs.status_code = response.status_code
                obs.content_type = ct
                obs.had_session_id = had_session
                if response.status_code == 404 and had_session:
                    obs.session_expired = True
                if response.status_code == 200 and ct.startswith("text/event-stream"):
                    return httpx_mod.Response(
                        status_code=response.status_code,
                        headers=response.headers,
                        stream=_ObservedSseStream(response.stream, obs),
                        extensions=response.extensions,
                        request=request,
                    )
            return response

        async def aclose(self) -> None:
            await inner.aclose()

    return _ObservedTransport()


def _unwrap_exceptions(exc: BaseException) -> list[BaseException]:
    """Flatten nested ``BaseExceptionGroup`` instances into leaf exceptions."""
    if isinstance(exc, BaseExceptionGroup):
        leaves: list[BaseException] = []
        for sub in exc.exceptions:
            leaves.extend(_unwrap_exceptions(sub))
        return leaves
    return [exc]


def _breaks_connection(exc: BaseException, obs: HttpObservation) -> bool:
    """Whether *exc* and *obs* indicate a broken connection by the structural rules."""
    if obs.session_expired or obs.frame_exceeded:
        return True
    for leaf in _unwrap_exceptions(exc):
        error_data = getattr(leaf, "error", None)
        if getattr(error_data, "code", None) == _CODE_CONNECTION_CLOSED:
            return True
    return False


def _classify_connect_error(name: str, target: ServerTarget, phase: str, exc: BaseException) -> ConnectionError:
    """Map an initial connection or first-walk failure to one of the five fixed phrases with no cause."""
    leaves = _unwrap_exceptions(exc)
    if any(isinstance(leaf, TimeoutError) for leaf in leaves):
        return _fixed_connection_error(f"{name}: did not answer in time")
    if phase == "walk":
        return _fixed_connection_error(f"{name}: sent a list that was rejected")
    for leaf in leaves:
        error_data = getattr(leaf, "error", None)
        if getattr(error_data, "code", None) == _CODE_UNSUPPORTED_PROTOCOL:
            return _fixed_connection_error(f"{name}: speaks no protocol this client does")
        if isinstance(leaf, RuntimeError) and "protocol version" in str(leaf).lower():
            return _fixed_connection_error(f"{name}: speaks no protocol this client does")
    if isinstance(target, StdioTarget) and any(isinstance(leaf, OSError) for leaf in leaves):
        return _fixed_connection_error(f"{name}: could not be started")
    return _fixed_connection_error(f"{name}: could not be reached")


def _fixed_connection_error(message: str) -> ConnectionError:
    """Construct a ``ConnectionError`` with suppressed context and no ``__cause__``."""
    err = ConnectionError(message)
    err.__cause__ = None
    err.__suppress_context__ = True
    return err


def _decode_resource_reply(sdk: _SdkModules, reply: Any, resource_bytes: int) -> ResourceReadResult:
    """Validate and decode a ``ReadResourceResult`` of exactly one item within *resource_bytes*."""
    contents = getattr(reply, "contents", None)
    if not isinstance(contents, list) or len(contents) != 1:
        return ResourceReadResult(error_kind=ErrorKind.unsupported, detail="resource reply must hold exactly one item")
    item = contents[0]
    if isinstance(item, sdk.TextResourceContents):
        encoded = item.text.encode("utf-8")
        if len(encoded) > resource_bytes:
            return ResourceReadResult(
                error_kind=ErrorKind.budget_exhausted,
                detail=f"resource body exceeds {resource_bytes} bytes",
            )
        return ResourceReadResult(
            text=item.text,
            mime_type=item.mime_type or "text/plain",
            size_bytes=len(encoded),
        )
    if isinstance(item, sdk.BlobResourceContents):
        blob = item.blob
        # Fast upper-bound rejection before allocating decoded bytes.
        if (len(blob) * 3) // 4 - 2 > resource_bytes:
            return ResourceReadResult(
                error_kind=ErrorKind.budget_exhausted,
                detail=f"resource body exceeds {resource_bytes} bytes",
            )
        try:
            raw = base64.b64decode(blob, validate=True)
        except ValueError:
            return ResourceReadResult(error_kind=ErrorKind.backend_unavailable, detail="the server refused the read")
        if len(raw) > resource_bytes:
            return ResourceReadResult(
                error_kind=ErrorKind.budget_exhausted,
                detail=f"resource body exceeds {resource_bytes} bytes",
            )
        return ResourceReadResult(
            data=raw,
            mime_type=item.mime_type or "application/octet-stream",
            size_bytes=len(raw),
        )
    return ResourceReadResult(error_kind=ErrorKind.unsupported, detail="unsupported resource content type")
