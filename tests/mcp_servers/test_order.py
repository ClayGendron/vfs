"""The order of one call to a server that acts as its caller: the store, then the walk, then a place and the send."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from tests.support.mcp_http import RecordingServer
from tests.support.per_caller import CountingStore
from vfs import AsyncVirtualFileSystem, Authority, Credential, Principal
from vfs.mcp_servers import transport as transport_module

if TYPE_CHECKING:
    import pytest

    from vfs import CredentialRequest

TOOL = "/mcp/mail/tools/act"


@dataclass(eq=False)
class _OrderStore(CountingStore):
    """A store that records, at each request, what the server had been sent and the places the call held."""

    server: RecordingServer = field(default_factory=RecordingServer)
    fs: AsyncVirtualFileSystem | None = None
    seen_at_ask: list[tuple[int, int, int | None]] = field(default_factory=list)

    async def get(self, request: CredentialRequest) -> Credential | None:
        owner = None
        if self.fs is not None:
            owner = self.fs._mcp.pools["mail"].live_owner(request.authority)
        free = owner.free_call_places if owner is not None else None
        walks, calls = len(self.server.rpc_seen("tools/list")), len(self.server.rpc_seen("tools/call"))
        self.seen_at_ask.append((walks, calls, free))
        return await super().get(request)


async def test_the_order_of_one_call(monkeypatch: pytest.MonkeyPatch) -> None:
    server = RecordingServer()
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    store = _OrderStore(server=server)
    fs = AsyncVirtualFileSystem()
    store.fs = fs
    await fs.add_mcp("mail", "https://mail.example/mcp", credentials=store, list_floor_ms=0, in_flight=2)
    ann = Authority.of(Principal("ann"))
    try:
        # A first call: the store is asked once, before the open, and the open's answer serves the send.
        assert (await fs.exec(TOOL, authority=ann)).success
        assert store.seen_at_ask == [(0, 0, None)] and len(server.rpc_seen("initialize")) == 1
        walks = len(server.rpc_seen("tools/list"))

        # A call on a live connection whose lists are due: the store is asked before the walk, holding no place.
        assert (await fs.exec(TOOL, authority=ann)).success
        assert store.seen_at_ask[1] == (walks, 1, 2), "the store is asked before the walk and with no place held"
        assert len(server.rpc_seen("tools/list")) > walks, "the lists were due, so the call walked them"
        assert len(store.asked) == 2 and len(server.rpc_seen("tools/call")) == 2
    finally:
        await fs.close()
