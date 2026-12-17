"""Lifecycle table for a kernel's connected, reserving, ending, and stranded MCP servers.

:class:`McpRegistry` coordinates ``add_mcp``, ``remove_mcp``, and kernel teardown
under the kernel's mount lock without ever awaiting network I/O or subprocess
startup while that lock is held.

This module is not public.
"""

from __future__ import annotations

import asyncio
import dataclasses
from typing import TYPE_CHECKING, Any

from vfs.mcp_servers import owner as owner_module
from vfs.mcp_servers.carrier import Carrier
from vfs.mcp_servers.transport import (
    HttpTarget,
    require_mcp_sdk,
    resolve_server_target,
    validate_add_mcp_args,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from vfs.mcp_servers.owner import ServerOwner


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
        if validated.store is not None:
            msg = "a server that acts as its caller, connected with a credential store, is not served yet"
            raise NotImplementedError(msg)
        require_mcp_sdk()
        target = resolve_server_target(validated)
        if validated.credential is not None and isinstance(target, HttpTarget):
            target = dataclasses.replace(target, carrier=Carrier(target.url, validated.credential))

        async with lock:
            if not is_open():
                msg = "Cannot add MCP server: filesystem is closed"
                raise ValueError(msg)
            if name in self._servers or name in self._reserving or name in self._ending:
                msg = f"MCP server {name!r} is already connected or in transition"
                raise ValueError(msg)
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
            async with lock:
                closed_meanwhile = not is_open() or self._reserving.get(name) is not owner
                if self._reserving.get(name) is owner:
                    del self._reserving[name]
            # A cancelled start has already joined its owner; the cancellation outranks the close.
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
