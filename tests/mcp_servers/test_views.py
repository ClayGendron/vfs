"""What each caller of a server that acts as its caller is shown, and what its first read waits for."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from tests.support.mcp_http import RecordingServer
from tests.support.per_caller import CountingStore, list_by_caller
from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.deadline import Deadline
from vfs.mcp_servers import transport as transport_module
from vfs.mcp_servers.registry import CallerOwner
from vfs.results import ErrorKind

if TYPE_CHECKING:
    import pytest

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BEN = Authority.of(Principal("ben"))
URL = "https://mail.example/mcp"


async def _mail(monkeypatch: pytest.MonkeyPatch) -> tuple[AsyncVirtualFileSystem, RecordingServer, CountingStore]:
    server = RecordingServer()
    list_by_caller(server)
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    store = CountingStore()
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("mail", URL, credentials=store)
    return fs, server, store


async def test_each_caller_is_shown_its_own_lists(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, server, _store = await _mail(monkeypatch)
    try:
        ann = await fs.ls("/mcp/mail/tools", authority=ANN)
        ben = await fs.ls("/mcp/mail/tools", authority=BEN)
        assert [str(row.path) for row in ann.rows] == ["/mcp/mail/tools/t-ann"]
        assert [str(row.path) for row in ben.rows] == ["/mcp/mail/tools/t-ben"]
        assert (await fs.exec("/mcp/mail/tools/t-ann", authority=ANN)).success
        refused = await fs.exec("/mcp/mail/tools/t-ann", authority=BEN)
        assert not refused.success, "Ben is not shown Ann's tool"
        assert len(server.rpc_seen("initialize")) == 2
        callable_by_ann = await fs._callable_tools(ANN)
        assert [str(p) for p in callable_by_ann if str(p).startswith("/mcp/")] == ["/mcp/mail/tools/t-ann"]
    finally:
        await fs.close()


async def test_a_first_read_waits_for_its_open_and_a_later_one_waits_for_no_walk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs, server, _store = await _mail(monkeypatch)
    try:
        first = await fs.stat("/mcp/mail/tools/t-ann", authority=ANN)
        assert first.success, first.errors
        assert len(server.rpc_seen("initialize")) == 1

        owner = fs._mcp.pools["mail"].live_owner(ANN)
        assert owner is not None
        held = asyncio.Event()

        async def _held_walk(*_args: object, **_kwargs: object) -> object:
            await held.wait()
            raise RuntimeError

        monkeypatch.setattr(owner, "_walk_client", _held_walk)
        walking = asyncio.create_task(owner.walk_now())
        await asyncio.sleep(0)
        assert owner.is_walking
        later = await fs.ls("/mcp/mail/tools", authority=ANN)
        assert [str(row.path) for row in later.rows] == ["/mcp/mail/tools/t-ann"]
        held.set()
        await walking
    finally:
        await fs.close()


async def test_a_listing_from_above_opens_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, server, store = await _mail(monkeypatch)
    try:
        assert (await fs.ls("/mcp", authority=ANN)).success
        assert (await fs.glob("/mcp/**", authority=ANN)).success
        assert await fs._callable_tools(ANN) == ()
        assert store.asked == [] and server.seen == []
    finally:
        await fs.close()


async def test_a_callers_connection_reads_as_its_owner_and_asks_before_it_sends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs, server, store = await _mail(monkeypatch)
    try:
        assert (await fs.stat("/mcp/mail/tools/t-ann", authority=ANN)).success
        with fs._mcp.view(ANN) as servers:
            assert list(servers) == ["mail"] and len(servers) == 1
            caller = servers["mail"]
            assert isinstance(caller, CallerOwner)
            assert caller.name == "mail" and caller.is_connected and not caller.last_walk_failed
            asked = len(store.asked)
            store.none_for = {"ann"}
            refused = await caller.call_tool(
                tool_name="t-ann",
                expected_digest="",
                arguments={},
                deadline=Deadline.after(1.0),
                commit_claim=_no_claim,
            )
            assert refused.error_kind == ErrorKind.permission_denied and not refused.claim_committed
            assert len(store.asked) == asked + 1 and server.rpc_seen("tools/call") == []
            caller.signal_stop()
            await caller.stop(timeout=1.0)
    finally:
        await fs.close()


async def _no_claim(_deadline: Deadline) -> None:
    return None


async def test_a_piped_line_opens_and_gathers_where_it_cannot_learn(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, server, store = await _mail(monkeypatch)
    try:
        await fs.grant("/mcp/mail", "anyone", "contribute", authority=SYSTEM)
        assert await fs.exec_takes_input("/mcp/mail/tools/t-ann", authority=ANN) is False
        assert len(server.rpc_seen("initialize")) == 1, "the line's question opened the caller's connection"
        store.none_for = {"ben"}
        assert await fs.exec_takes_input("/mcp/mail/tools/t-ben", authority=BEN) is True
        refused = await fs.exec("/mcp/mail/tools/t-ben", stdin=b"gathered", authority=BEN)
        assert refused.errors[0].kind == ErrorKind.permission_denied
        assert server.rpc_seen("tools/call") == []
    finally:
        await fs.close()
