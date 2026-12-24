"""Host lifecycle tests for ``add_mcp``, ``remove_mcp``, ``mcp_servers``, and ``close``."""

from __future__ import annotations

import asyncio
import gc
import json
import sys
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

import httpx2
import mcp.types as types
import pytest
from mcp.client.stdio import StdioServerParameters
from mcp.server.lowlevel.server import Server
from mcp.shared.exceptions import MCPError

from mcp import Client
from vfs import AsyncVirtualFileSystem, Authority, VirtualFileSystem
from vfs.deadline import monotonic as real_monotonic
from vfs.mcp_servers import owner as owner_module
from vfs.mcp_servers import transport as transport_module
from vfs.mcp_servers.snapshot import MCP_CONNECT_MS
from vfs.results import ErrorKind

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable


def _minimal_server(name: str = "s") -> Server[Any]:
    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[types.Tool(name="ping", input_schema={"type": "object"})])

    return Server(name, on_list_tools=on_list_tools)


def _patch_in_process_clients(
    monkeypatch: pytest.MonkeyPatch,
    factory: Callable[[str, Any], Any],
) -> None:
    """Replace SDK transport creation so URLs/commands connect to test-supplied clients."""

    @asynccontextmanager
    async def _open(target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        built = factory(target, observer)
        if isinstance(built, Server):
            async with Client(built, cache=None, input_required_max_rounds=0) as client:
                yield client
        else:
            async with built as client:
                yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)


async def test_a_server_is_named_by_one_word(monkeypatch: pytest.MonkeyPatch) -> None:
    started = 0

    def _make(_target: Any, _observer: Any) -> Server[Any]:
        nonlocal started
        started += 1
        return _minimal_server()

    _patch_in_process_clients(monkeypatch, _make)
    fs = AsyncVirtualFileSystem()
    try:
        for bad_type in (123, None, b"maps"):
            with pytest.raises(TypeError):
                await fs.add_mcp(bad_type, "https://maps.example/mcp")  # ty: ignore[invalid-argument-type]

        for bad_name in ("", ".", "..", "-maps", ".hidden", "a/b", "two words", "x" * 65, "café", "a\nb"):
            with pytest.raises(ValueError):
                await fs.add_mcp(bad_name, "https://maps.example/mcp")
        assert started == 0

        await fs.add_mcp("maps", "https://maps.example/mcp")
        assert started == 1
        with pytest.raises(ValueError):
            await fs.add_mcp("maps", "https://maps.example/mcp")
        assert started == 1

        # A name still being connected raises ValueError without starting a second connection.
        gate = asyncio.Event()
        entered = asyncio.Event()

        @asynccontextmanager
        async def _slow_open(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
            nonlocal started
            started += 1
            entered.set()
            await gate.wait()
            async with Client(_minimal_server("slow"), cache=None, input_required_max_rounds=0) as client:
                yield client

        monkeypatch.setattr(owner_module, "open_mcp_client", _slow_open)
        first = asyncio.create_task(fs.add_mcp("pending", "https://slow.example/mcp"))
        await entered.wait()
        with pytest.raises(ValueError):
            await fs.add_mcp("pending", "https://slow.example/mcp")
        assert started == 2
        gate.set()
        await first
    finally:
        await fs.close()


async def test_the_shapes_of_server(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Any] = []

    def _make(target: Any, _observer: Any) -> Server[Any]:
        seen.append(target)
        return _minimal_server()

    _patch_in_process_clients(monkeypatch, _make)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("http_srv", "http://maps.example:8080/mcp?v=1")
        await fs.add_mcp("https_srv", "https://maps.example/mcp")
        await fs.add_mcp("list_srv", [sys.executable, "-c", "pass"])
        await fs.add_mcp("tuple_srv", (sys.executable, "-c", "pass"))
        assert len(seen) == 4

        bad_urls = [
            "",
            "ftp://maps.example/mcp",
            "file:///tmp/mcp",
            "https://user@maps.example/mcp",
            "https://user:secret@maps.example/mcp",
            "https://maps.example/mcp#frag",
            "https://maps.example/mcp#",
            "https:///no-host",
            "https://maps.example/bad space",
            "https://maps.example:notaport/mcp",
        ]
        for url in bad_urls:
            with pytest.raises(ValueError):
                await fs.add_mcp("bad_url", url)

        for bad_cmd in (
            [],
            (),
            [""],
            [sys.executable, "arg\x00nul"],
            ["definitely-not-a-real-vfs-command-xyz-987654"],
        ):
            with pytest.raises(ValueError):
                await fs.add_mcp("bad_cmd", bad_cmd)

        for bad_type in (
            b"https://maps.example/mcp",
            {"url": "https://maps.example/mcp"},
            StdioServerParameters(command=sys.executable),
            [sys.executable, 42],
        ):
            with pytest.raises(TypeError):
                await fs.add_mcp("bad_type", bad_type)  # ty: ignore[invalid-argument-type]
    finally:
        await fs.close()


async def test_a_failed_connection_raises_and_leaves_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    active_owners = 0
    try:
        # 1. Server refuses connection; message holds neither URL nor command nor SDK text.
        @asynccontextmanager
        async def _refuse(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
            nonlocal active_owners
            active_owners += 1
            try:
                raise OSError("connect refused https://secret.example/token-abc")
                yield  # pragma: no cover
            finally:
                active_owners -= 1

        monkeypatch.setattr(owner_module, "open_mcp_client", _refuse)
        with pytest.raises(ConnectionError) as exc_info:
            await fs.add_mcp("maps", "https://secret.example/token-abc")
        assert str(exc_info.value) == "maps: could not be reached"
        assert exc_info.value.__cause__ is None
        assert "secret.example" not in str(exc_info.value)
        assert fs.mcp_servers() == ()
        assert active_owners == 0

        # 2. First walk fails (list request error).
        async def _broken_list(ctx: Any, params: Any) -> types.ListToolsResult:
            raise MCPError(code=-32603, message="secret backend details")

        broken_srv = Server("broken", on_list_tools=_broken_list)
        _patch_in_process_clients(monkeypatch, lambda _t, _o: broken_srv)
        with pytest.raises(ConnectionError) as walk_exc:
            await fs.add_mcp("maps", "https://secret.example/token-abc")
        assert str(walk_exc.value) == "maps: sent a list that was rejected"
        assert walk_exc.value.__cause__ is None
        assert fs.mcp_servers() == ()

        # 3. Slower than MCP_CONNECT_MS on a moved clock.
        now = [100.0]
        monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])

        async def _slow_list(ctx: Any, params: Any) -> types.ListToolsResult:
            now[0] += (MCP_CONNECT_MS / 1000.0) + 1.0
            return types.ListToolsResult(
                tools=[types.Tool(name="a", input_schema={"type": "object"})], next_cursor="p2"
            )

        slow_srv = Server("slow", on_list_tools=_slow_list)
        _patch_in_process_clients(monkeypatch, lambda _t, _o: slow_srv)
        with pytest.raises(ConnectionError) as timeout_exc:
            await fs.add_mcp("maps", "https://secret.example/token-abc")
        assert str(timeout_exc.value) == "maps: did not answer in time"
        assert timeout_exc.value.__cause__ is None
        assert fs.mcp_servers() == ()
        monkeypatch.setattr("vfs.deadline.monotonic", real_monotonic)

        # 4. Cancelled add_mcp releases the name, ends the owner, and propagates CancelledError.
        entered = asyncio.Event()
        exited = asyncio.Event()

        @asynccontextmanager
        async def _hanging(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
            entered.set()
            try:
                await asyncio.Event().wait()
                yield  # pragma: no cover
            finally:
                exited.set()

        monkeypatch.setattr(owner_module, "open_mcp_client", _hanging)
        task = asyncio.create_task(fs.add_mcp("maps", "https://secret.example/token-abc"))
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert exited.is_set()
        assert fs.mcp_servers() == ()

        # Name is free after all failures and cancellation.
        _patch_in_process_clients(monkeypatch, lambda _t, _o: _minimal_server())
        await fs.add_mcp("maps", "https://maps.example/mcp")
        assert fs.mcp_servers() == ("maps",)
    finally:
        await fs.close()


async def test_nothing_is_awaited_under_the_mount_lock(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    try:

        @asynccontextmanager
        async def _lock_checking(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
            assert not fs._mount_lock.locked()
            async with fs._mount_lock:
                pass
            async with Client(_minimal_server(), cache=None, input_required_max_rounds=0) as client:
                yield client

        monkeypatch.setattr(owner_module, "open_mcp_client", _lock_checking)
        await fs.add_mcp("maps", "https://maps.example/mcp")
        assert fs.mcp_servers() == ("maps",)
    finally:
        await fs.close()


async def test_without_the_extra_add_mcp_raises_and_the_head_is_served(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(transport_module, "load_library", lambda _name: None)
    fs = AsyncVirtualFileSystem()
    try:
        with pytest.raises(ImportError, match=r"pip install 'vfs-py\[mcp\]'"):
            await fs.add_mcp("maps", "https://maps.example/mcp")
        assert fs.mcp_servers() == ()
        listed = await fs.ls("/mcp", authority=Authority.system())
        assert listed.success and listed.paths == ()
        statted = await fs.stat("/mcp", authority=Authority.system())
        assert statted.success and statted.paths == ("/mcp",)
    finally:
        await fs.close()


async def test_a_hundred_servers_connect(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_in_process_clients(monkeypatch, lambda _t, _o: _minimal_server())
    fs = AsyncVirtualFileSystem()
    try:
        for idx in range(100):
            await fs.add_mcp(f"srv_{idx:03d}", f"https://s{idx}.example/mcp")
        assert len(fs.mcp_servers()) == 100
        assert fs.mcp_servers()[0] == "srv_000"
        assert fs.mcp_servers()[-1] == "srv_099"
    finally:
        await fs.close()


async def test_remove_withdraws_the_name_before_the_connection_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    exit_entered = asyncio.Event()
    allow_exit = asyncio.Event()

    @asynccontextmanager
    async def _gated_exit(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        async with Client(_minimal_server(), cache=None, input_required_max_rounds=0) as client:
            try:
                yield client
            finally:
                exit_entered.set()
                await allow_exit.wait()

    monkeypatch.setattr(owner_module, "open_mcp_client", _gated_exit)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        removing = asyncio.create_task(fs.remove_mcp("maps"))
        await exit_entered.wait()
        # Withdrawn immediately even before connection teardown finishes.
        assert fs.mcp_servers() == ()
        missing = await fs.stat("/mcp/maps", authority=Authority.system())
        assert not missing.success and missing.errors[0].kind is ErrorKind.not_found
        allow_exit.set()
        await removing
    finally:
        await fs.close()


async def test_close_ends_every_owner_and_keeps_one_it_could_not(monkeypatch: pytest.MonkeyPatch) -> None:
    allow_stuck_exit = asyncio.Event()
    closed_names: list[str] = []

    @asynccontextmanager
    async def _selective_exit(target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        async with Client(_minimal_server(), cache=None, input_required_max_rounds=0) as client:
            try:
                yield client
            finally:
                if "stuck" in target.url:
                    await allow_stuck_exit.wait()
                    closed_names.append("stuck")
                else:
                    closed_names.append("fast")

    monkeypatch.setattr(owner_module, "open_mcp_client", _selective_exit)
    fs = AsyncVirtualFileSystem(close_timeout=0.05)
    await fs.add_mcp("fast", "https://fast.example/mcp")
    await fs.add_mcp("stuck", "https://stuck.example/mcp")

    with pytest.raises(TimeoutError):
        await fs.close()
    assert "fast" in closed_names
    assert "stuck" not in closed_names

    allow_stuck_exit.set()
    await fs.close()
    assert "stuck" in closed_names


async def test_close_during_add_mcp_leaves_no_child(monkeypatch: pytest.MonkeyPatch) -> None:
    entered = asyncio.Event()
    exited = asyncio.Event()

    @asynccontextmanager
    async def _slow_open(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        entered.set()
        try:
            await asyncio.Event().wait()
            yield  # pragma: no cover
        finally:
            exited.set()

    monkeypatch.setattr(owner_module, "open_mcp_client", _slow_open)
    fs = AsyncVirtualFileSystem()
    adding = asyncio.create_task(fs.add_mcp("maps", "https://maps.example/mcp"))
    await entered.wait()
    await fs.close()
    with pytest.raises(ValueError, match="filesystem is closed"):
        await adding
    assert exited.is_set()
    assert fs.mcp_servers() == ()


async def test_an_add_mcp_cancelled_while_close_drains_it_stays_cancelled(monkeypatch: pytest.MonkeyPatch) -> None:
    entered = asyncio.Event()
    exited = asyncio.Event()

    @asynccontextmanager
    async def _slow_open(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        entered.set()
        try:
            await asyncio.Event().wait()
            yield  # pragma: no cover
        finally:
            exited.set()

    monkeypatch.setattr(owner_module, "open_mcp_client", _slow_open)
    fs = AsyncVirtualFileSystem()
    adding = asyncio.create_task(fs.add_mcp("maps", "https://maps.example/mcp"))
    await entered.wait()
    closing = asyncio.create_task(fs.close())
    while fs._mcp._reserving:
        await asyncio.sleep(0)
    # Close has taken the reservation; the add is cancelled before it sees that.
    adding.cancel()
    with pytest.raises(asyncio.CancelledError):
        await adding
    assert adding.cancelled()
    assert exited.is_set()
    await closing
    assert fs.mcp_servers() == ()
    assert not fs._mcp._reserving


async def test_an_add_mcp_cancelled_twice_leaves_its_child_for_close_to_wait_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guards a child that is slow to end, and its owner's task, still alive once ``close`` has returned."""
    entered, leaving, let_go, left = (asyncio.Event() for _ in range(4))

    @asynccontextmanager
    async def _slow_to_leave(_target: Any, *, frame_bytes: int) -> AsyncGenerator[Any, None]:
        entered.set()
        try:
            await asyncio.Event().wait()
            yield  # pragma: no cover
        finally:
            leaving.set()
            await let_go.wait()
            left.set()

    monkeypatch.setattr(owner_module, "open_mcp_client", _slow_to_leave)
    fs = AsyncVirtualFileSystem()
    adding = asyncio.create_task(fs.add_mcp("maps", "https://maps.example/mcp"))
    await entered.wait()
    (owner,) = fs._mcp._reserving.values()
    adding.cancel()
    await leaving.wait()
    assert not adding.done(), "the first cancellation waits for the child"
    adding.cancel()
    with pytest.raises(asyncio.CancelledError):
        await adding
    assert not owner.is_done

    # The child ends only once the close asks its owner to stop.
    stop = owner_module.ServerOwner.stop

    async def _let_go_then_stop(asked: Any, *, timeout: float | None) -> None:
        let_go.set()
        await stop(asked, timeout=timeout)

    monkeypatch.setattr(owner_module.ServerOwner, "stop", _let_go_then_stop)
    await fs.close()
    assert left.is_set()
    assert owner.is_done
    assert not fs._mcp._stranded


async def test_an_owner_an_add_mcp_left_behind_is_forgotten_as_it_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    entered, leaving, let_go = (asyncio.Event() for _ in range(3))

    @asynccontextmanager
    async def _slow_to_leave(_target: Any, *, frame_bytes: int) -> AsyncGenerator[Any, None]:
        entered.set()
        try:
            await asyncio.Event().wait()
            yield  # pragma: no cover
        finally:
            leaving.set()
            await let_go.wait()

    monkeypatch.setattr(owner_module, "open_mcp_client", _slow_to_leave)
    fs = AsyncVirtualFileSystem()
    try:
        adding = asyncio.create_task(fs.add_mcp("maps", "https://maps.example/mcp"))
        await entered.wait()
        (owner,) = fs._mcp._reserving.values()
        adding.cancel()
        await leaving.wait()
        adding.cancel()
        with pytest.raises(asyncio.CancelledError):
            await adding
        assert list(fs._mcp._stranded.values()) == [owner]
        let_go.set()
        await owner.stop(timeout=None)
        await asyncio.sleep(0)
        assert not fs._mcp._stranded
    finally:
        await fs.close()


async def test_close_during_remove_mcp(monkeypatch: pytest.MonkeyPatch) -> None:
    exit_entered = asyncio.Event()
    allow_exit = asyncio.Event()
    exited = asyncio.Event()

    @asynccontextmanager
    async def _gated_exit(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        async with Client(_minimal_server(), cache=None, input_required_max_rounds=0) as client:
            try:
                yield client
            finally:
                exit_entered.set()
                await allow_exit.wait()
                exited.set()

    monkeypatch.setattr(owner_module, "open_mcp_client", _gated_exit)
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("maps", "https://maps.example/mcp")
    removing = asyncio.create_task(fs.remove_mcp("maps"))
    await exit_entered.wait()
    closing = asyncio.create_task(fs.close())
    await asyncio.sleep(0)
    assert not closing.done()
    allow_exit.set()
    await asyncio.gather(removing, closing)
    assert exited.is_set()


async def test_add_mcp_while_the_old_owner_is_ending_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    exit_entered = asyncio.Event()
    allow_exit = asyncio.Event()

    @asynccontextmanager
    async def _gated_exit(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        async with Client(_minimal_server(), cache=None, input_required_max_rounds=0) as client:
            try:
                yield client
            finally:
                exit_entered.set()
                await allow_exit.wait()

    monkeypatch.setattr(owner_module, "open_mcp_client", _gated_exit)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        removing = asyncio.create_task(fs.remove_mcp("maps"))
        await exit_entered.wait()
        with pytest.raises(ValueError):
            await fs.add_mcp("maps", "https://maps.example/mcp")
        allow_exit.set()
        await removing
        # Once the old owner finished ending, the name can be connected again.
        _patch_in_process_clients(monkeypatch, lambda _t, _o: _minimal_server())
        await fs.add_mcp("maps", "https://maps.example/mcp")
        assert fs.mcp_servers() == ("maps",)
    finally:
        await fs.close()


async def test_remove_mcp_past_the_close_timeout_raises_and_leaves_the_owner_to_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allow_exit = asyncio.Event()
    exited = asyncio.Event()

    @asynccontextmanager
    async def _gated_exit(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        async with Client(_minimal_server(), cache=None, input_required_max_rounds=0) as client:
            try:
                yield client
            finally:
                await allow_exit.wait()
                exited.set()

    monkeypatch.setattr(owner_module, "open_mcp_client", _gated_exit)
    fs = AsyncVirtualFileSystem(close_timeout=0.05)
    await fs.add_mcp("maps", "https://maps.example/mcp")

    with pytest.raises(TimeoutError):
        await fs.remove_mcp("maps")
    assert fs.mcp_servers() == ()
    assert not exited.is_set()
    # Still refused while ending.
    with pytest.raises(ValueError):
        await fs.add_mcp("maps", "https://maps.example/mcp")

    allow_exit.set()
    await fs.close()
    assert exited.is_set()

    # Also verify a stranded owner that finishes on its own before close() frees the name cleanly.
    allow_exit2 = asyncio.Event()
    exited2 = asyncio.Event()

    @asynccontextmanager
    async def _gated_exit2(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        async with Client(_minimal_server(), cache=None, input_required_max_rounds=0) as client:
            try:
                yield client
            finally:
                await allow_exit2.wait()
                exited2.set()

    monkeypatch.setattr(owner_module, "open_mcp_client", _gated_exit2)
    fs2 = AsyncVirtualFileSystem(close_timeout=0.05)
    try:
        await fs2.add_mcp("maps", "https://maps.example/mcp")
        with pytest.raises(TimeoutError):
            await fs2.remove_mcp("maps")
        allow_exit2.set()
        await asyncio.wait_for(exited2.wait(), timeout=2.0)
        for _ in range(20):
            if "maps" not in fs2._mcp.ending:
                break
            await asyncio.sleep(0)
        assert "maps" not in fs2._mcp.ending
    finally:
        await fs2.close()


async def test_a_closed_file_system_refuses_both() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.close()
    with pytest.raises(ValueError, match="filesystem is closed"):
        await fs.add_mcp("maps", "https://maps.example/mcp")
    with pytest.raises(ValueError, match="filesystem is closed"):
        await fs.remove_mcp("maps")


async def test_remove_of_an_unknown_name_raises_and_a_request_in_flight_is_answered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read_started = asyncio.Event()

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=[types.Resource(uri="maps://slow", name="slow")])

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        read_started.set()
        await asyncio.Event().wait()
        return types.ReadResourceResult(contents=[])  # pragma: no cover

    srv = Server("maps", on_list_resources=on_list_resources, on_read_resource=on_read_resource)
    _patch_in_process_clients(monkeypatch, lambda _t, _o: srv)
    fs = AsyncVirtualFileSystem()
    try:
        with pytest.raises(ValueError):
            await fs.remove_mcp("unknown")

        await fs.add_mcp("maps", "https://maps.example/mcp")
        res_path = (await fs.ls("/mcp/maps/resources", authority=Authority.system())).paths[0]
        in_flight = asyncio.create_task(fs.read(str(res_path), authority=Authority.system()))
        await read_started.wait()
        await fs.remove_mcp("maps")
        answer = await in_flight
        assert not answer.success
        assert answer.errors[0].kind is ErrorKind.backend_unavailable
    finally:
        await fs.close()


async def test_mcp_servers_is_in_name_order(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_in_process_clients(monkeypatch, lambda _t, _o: _minimal_server())
    fs = AsyncVirtualFileSystem()
    try:
        for name in ("zebra", "alpha", "middle"):
            await fs.add_mcp(name, f"https://{name}.example/mcp")
        assert fs.mcp_servers() == ("alpha", "middle", "zebra")
    finally:
        await fs.close()


async def test_the_three_bounds_are_the_hosts_to_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_in_process_clients(monkeypatch, lambda _t, _o: _minimal_server())
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp(
            "raised",
            "https://maps.example/mcp",
            list_floor_ms=0,
            catalogue_bytes=32 * 1024 * 1024,
            resource_bytes=32 * 1024 * 1024,
            in_flight=32,
        )
        assert fs.mcp_servers() == ("raised",)

        for kw in ("list_floor_ms", "catalogue_bytes", "resource_bytes", "in_flight"):
            for bad_type in (True, False, 1.5, "10"):
                bad_kwargs: dict[str, Any] = {kw: bad_type}
                with pytest.raises(TypeError):
                    await fs.add_mcp("bad", "https://maps.example/mcp", **bad_kwargs)

        with pytest.raises(ValueError):
            await fs.add_mcp("bad", "https://maps.example/mcp", list_floor_ms=-1)
        for kw in ("catalogue_bytes", "resource_bytes", "in_flight"):
            for bad_val in (0, -5):
                bad_val_kwargs: dict[str, Any] = {kw: bad_val}
                with pytest.raises(ValueError):
                    await fs.add_mcp("bad", "https://maps.example/mcp", **bad_val_kwargs)
    finally:
        await fs.close()


async def test_a_connection_error_holds_a_fixed_phrase_and_no_cause(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    try:
        cases: list[tuple[str, Any, Exception, str]] = [
            (
                "s_start",
                [sys.executable, "-c", "pass"],
                FileNotFoundError("secret /path/to/bin"),
                "could not be started",
            ),
            ("s_reach", "https://secret.host/key=123", OSError("dial secret.host"), "could not be reached"),
            ("s_time", "https://secret.host/key=123", TimeoutError("timed out secret.host"), "did not answer in time"),
            (
                "s_proto",
                "https://secret.host/key=123",
                MCPError(code=-32022, message="bad version secret"),
                "speaks no protocol this client does",
            ),
        ]
        for srv_name, target_arg, exc_to_raise, phrase in cases:

            @asynccontextmanager
            async def _fail(
                _target: Any, *, frame_bytes: int, observer: Any = None, _err: Exception = exc_to_raise
            ) -> AsyncGenerator[Any, None]:
                raise _err
                yield  # pragma: no cover

            monkeypatch.setattr(owner_module, "open_mcp_client", _fail)
            with pytest.raises(ConnectionError) as raised:
                await fs.add_mcp(srv_name, target_arg)
            assert str(raised.value) == f"{srv_name}: {phrase}"
            assert raised.value.__cause__ is None
            assert raised.value.__suppress_context__ is True
            assert "secret" not in str(raised.value)
    finally:
        await fs.close()


async def test_remove_mcp_non_str_raises_type_error_and_exec_takes_input_is_false() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        bad_name: Any = 123
        with pytest.raises(TypeError, match="str"):
            await fs.remove_mcp(bad_name)
        assert await fs.exec_takes_input("/mcp/maps/tools/geocode") is False
    finally:
        await fs.close()


def test_sync_add_mcp_remove_mcp_and_mcp_servers(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_in_process_clients(monkeypatch, lambda _t, _o: _minimal_server("sync"))
    fs = VirtualFileSystem()
    try:
        assert fs.mcp_servers() == ()
        fs.add_mcp("maps", "https://maps.example/mcp")
        assert fs.mcp_servers() == ("maps",)
        assert fs.ls("/mcp", authority=Authority.system()).paths == ("/mcp/maps",)
        fs.remove_mcp("maps")
        assert fs.mcp_servers() == ()
    finally:
        fs.close()
    assert fs.mcp_servers() == ()


async def test_add_mcp_close_races_at_lock_boundaries(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_in_process_clients(monkeypatch, lambda _t, _o: _minimal_server("race"))

    # 1. close() empties _mounts while add_mcp is waiting to acquire _mount_lock.
    fs1 = AsyncVirtualFileSystem()
    async with fs1._mount_lock:
        add_task = asyncio.create_task(fs1.add_mcp("maps", "https://maps.example/mcp"))
        await asyncio.sleep(0)
        fs1._mounts = {}
    with pytest.raises(ValueError, match="filesystem is closed"):
        await add_task
    await fs1.close()

    # 2. close() runs right after owner.start() returns, before add_mcp re-acquires _mount_lock to publish.
    fs2 = AsyncVirtualFileSystem()
    orig_create = owner_module.create_owner

    def _wrapping_create(*args: Any, **kwargs: Any) -> Any:
        owner = orig_create(*args, **kwargs)
        orig_start = owner.start

        async def _start_then_close() -> None:
            await orig_start()
            await fs2.close()

        owner.start = _start_then_close  # type: ignore[method-assign]
        return owner

    monkeypatch.setattr(owner_module, "create_owner", _wrapping_create)
    with pytest.raises(ValueError, match="filesystem is closed"):
        await fs2.add_mcp("maps", "https://maps.example/mcp")
    assert fs2.mcp_servers() == ()


async def test_remove_mcp_cleans_ending_when_owner_finishes_before_lock_reacquired(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_in_process_clients(monkeypatch, lambda _t, _o: _minimal_server("race_end"))
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        owner = fs._mcp.servers["maps"]
        orig_stop = owner.stop

        async def _stop_finishes_then_times_out(*, timeout: float | None) -> None:
            await orig_stop(timeout=timeout)
            assert owner.is_done is True
            raise TimeoutError("simulated timeout after owner finished")

        owner.stop = _stop_finishes_then_times_out  # type: ignore[method-assign]
        with pytest.raises(TimeoutError):
            await fs.remove_mcp("maps")

        # Name must NOT be permanently wedged in _mcp.ending when owner is already done.
        assert "maps" not in fs._mcp.ending
        await fs.add_mcp("maps", "https://maps.example/mcp")
        assert fs.mcp_servers() == ("maps",)
    finally:
        await fs.close()


async def test_cancelled_add_mcp_leaves_no_unretrieved_future_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered = asyncio.Event()
    never = asyncio.Event()

    @asynccontextmanager
    async def _blocking_open(_target: Any, *, frame_bytes: int) -> AsyncGenerator[Any, None]:
        entered.set()
        await never.wait()
        yield None  # pragma: no cover

    monkeypatch.setattr(owner_module, "open_mcp_client", _blocking_open)

    loop = asyncio.get_running_loop()
    unhandled: list[dict[str, Any]] = []
    prev_handler = loop.get_exception_handler()
    loop.set_exception_handler(lambda _loop, ctx: unhandled.append(ctx))
    fs = AsyncVirtualFileSystem()
    try:
        task = asyncio.create_task(fs.add_mcp("maps", "https://maps.example/mcp"))
        await asyncio.wait_for(entered.wait(), timeout=2.0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        # Force garbage collection of the cancelled owner's _initial_ready future.
        gc.collect()
        await asyncio.sleep(0)
        assert unhandled == []
    finally:
        loop.set_exception_handler(prev_handler)
        await fs.close()


def _held_delete_transport(*, list_ok: bool, delete_seen: asyncio.Event, delete_ended: list[str]) -> Any:
    """An HTTP server that opens a session, answers or rejects ``tools/list``, and never answers the DELETE."""

    def _reply(payload: dict[str, Any], request: httpx2.Request, **headers: str) -> httpx2.Response:
        hdrs = {"content-type": "application/json", **headers}
        return httpx2.Response(200, headers=hdrs, content=json.dumps(payload).encode(), request=request)

    class _Held(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            if request.method == "GET":
                return httpx2.Response(405, request=request)
            if request.method == "DELETE":
                delete_seen.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    delete_ended.append("abandoned")
                    raise
            body = json.loads(request.content)
            method = body.get("method", "")
            if method == "initialize":
                result = {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "held", "version": "1"},
                }
                session = {"mcp-session-id": "s1"}
                return _reply({"jsonrpc": "2.0", "id": body["id"], "result": result}, request, **session)
            if method == "tools/list" and list_ok:
                tools = {"tools": [{"name": "ping", "inputSchema": {"type": "object"}}]}
                return _reply({"jsonrpc": "2.0", "id": body["id"], "result": tools}, request)
            if "id" in body:
                error = {"code": -32603, "message": "no"}
                return _reply({"jsonrpc": "2.0", "id": body["id"], "error": error}, request)
            return httpx2.Response(202, request=request)

    return _Held()


async def test_a_failed_first_walk_leaves_a_held_session_within_the_connect_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    delete_seen = asyncio.Event()
    delete_ended: list[str] = []
    monkeypatch.setattr(
        transport_module,
        "build_http_transport",
        lambda: _held_delete_transport(list_ok=False, delete_seen=delete_seen, delete_ended=delete_ended),
    )
    monkeypatch.setattr(owner_module, "MCP_CONNECT_MS", 500)
    fs = AsyncVirtualFileSystem()
    try:
        # The server holds its DELETE forever; the guard is ten times the patched connect bound.
        with pytest.raises(ConnectionError, match="sent a list that was rejected"):
            await asyncio.wait_for(fs.add_mcp("held", "https://held.example/mcp"), timeout=5.0)
        assert delete_seen.is_set()
        assert delete_ended == ["abandoned"]
        assert fs.mcp_servers() == ()
    finally:
        await fs.close()


async def test_remove_mcp_leaves_a_held_session_within_the_leave_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    delete_seen = asyncio.Event()
    delete_ended: list[str] = []
    monkeypatch.setattr(
        transport_module,
        "build_http_transport",
        lambda: _held_delete_transport(list_ok=True, delete_seen=delete_seen, delete_ended=delete_ended),
    )
    monkeypatch.setattr(owner_module, "_LEAVE_MS", 200)
    fs = AsyncVirtualFileSystem(close_timeout=30.0)
    try:
        await fs.add_mcp("held", "https://held.example/mcp")
        # The owner ends well inside close_timeout: remove_mcp raises no TimeoutError.
        await asyncio.wait_for(fs.remove_mcp("held"), timeout=5.0)
        assert delete_seen.is_set()
        assert delete_ended == ["abandoned"]
        assert fs.mcp_servers() == ()
        assert fs._mcp.ending == {}
    finally:
        await fs.close()
