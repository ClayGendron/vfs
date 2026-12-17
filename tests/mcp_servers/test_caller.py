"""Who the caller of a server that acts as its caller is, and who is refused before the host's store."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests.support.mcp_http import RecordingServer
from tests.support.per_caller import CountingStore
from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.mcp_servers import transport as transport_module
from vfs.mcp_servers.pool import NAMELESS_DETAIL, NO_CREDENTIAL_DETAIL, caller_key
from vfs.results import ErrorKind

if TYPE_CHECKING:
    import pytest

SYSTEM = Authority.system()
ANN = Principal("ann")
BEN = Principal("ben")
AGENT = Principal("agent", "service")
URL = "https://mail.example/mcp"


async def _mail(
    monkeypatch: pytest.MonkeyPatch, store: CountingStore
) -> tuple[AsyncVirtualFileSystem, RecordingServer]:
    server = RecordingServer()
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("mail", URL, credentials=store)
    await fs.grant("/mcp/mail", "anyone", "contribute", authority=SYSTEM)
    return fs, server


async def test_only_a_caller_with_no_name_is_refused_before_the_store(monkeypatch: pytest.MonkeyPatch) -> None:
    store = CountingStore()
    fs, server = await _mail(monkeypatch, store)
    try:
        nameless = await fs.exec("/mcp/mail/tools/act", authority=Authority.anonymous())
        assert (nameless.exit_code, nameless.errors[0].kind) == (126, ErrorKind.unauthenticated)
        assert nameless.errors[0].message.endswith(NAMELESS_DETAIL)
        assert store.asked == [] and server.seen == []

        store.answers = None
        store.none_for = {"system", "agent"}
        for who in (SYSTEM, Authority.on_behalf_of({ANN, BEN}, actor=AGENT)):
            answered = await fs.exec("/mcp/mail/tools/act", authority=who)
            assert (answered.exit_code, answered.errors[0].kind) == (126, ErrorKind.permission_denied)
            assert answered.errors[0].message.endswith(NO_CREDENTIAL_DETAIL)
            assert store.asked[-1].authority == who
        assert len(store.asked) == 2 and server.seen == []
    finally:
        await fs.close()


def test_an_agent_for_ann_and_ann_have_two_connections() -> None:
    ann = Authority.of(ANN)
    service_ann = Authority.of(Principal("ann", "service"))
    for_ann = Authority.on_behalf_of({ANN}, actor=AGENT)
    for_ann_and_ben = Authority.on_behalf_of({ANN, BEN}, actor=AGENT)
    for_ben_and_ann = Authority.on_behalf_of({BEN, ANN}, actor=AGENT)
    keys = [caller_key(who) for who in (ann, service_ann, for_ann, for_ann_and_ben, SYSTEM)]
    assert len(set(keys)) == 5
    assert caller_key(for_ann_and_ben) == caller_key(for_ben_and_ann)
    assert caller_key(ann.in_session("/tmp/sessions/s1")) == caller_key(ann.in_session("/tmp/sessions/s2"))
    assert caller_key(Authority.anonymous()) is None


async def test_each_kind_of_caller_opens_a_connection_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    store = CountingStore()
    fs, server = await _mail(monkeypatch, store)
    try:
        callers = (
            Authority.of(ANN),
            Authority.of(Principal("ann", "service")),
            Authority.on_behalf_of({ANN}, actor=AGENT),
            Authority.on_behalf_of({ANN, BEN}, actor=AGENT),
            Authority.on_behalf_of({BEN, ANN}, actor=AGENT),
            SYSTEM,
        )
        for who in callers:
            called = await fs.exec("/mcp/mail/tools/act", authority=who)
            assert called.success, called.errors
        assert len(server.rpc_seen("initialize")) == 5
        assert fs._mcp.pools["mail"].held() == 5
    finally:
        await fs.close()


async def test_a_caller_below_list_is_answered_as_an_unconnected_name(monkeypatch: pytest.MonkeyPatch) -> None:
    store = CountingStore()
    server = RecordingServer()
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("mail", URL, credentials=store)
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        for who in (Authority.on_behalf_of({ANN, BEN}, actor=AGENT), Authority.anonymous()):
            called = await fs.exec("/mcp/mail/tools/act", authority=who)
            unconnected = await fs.exec("/mcp/nowhere/tools/act", authority=who)
            assert called.errors[0].kind == unconnected.errors[0].kind
            assert called.exit_code == unconnected.exit_code
            stat = await fs.stat("/mcp/mail/tools/act", authority=who)
            assert stat.errors[0].kind == (await fs.stat("/mcp/nowhere/tools/act", authority=who)).errors[0].kind
        assert store.asked == [] and server.seen == []
        shown = await fs.stat("/mcp/mail/tools/act", authority=SYSTEM)
        assert shown.success, shown.errors
        assert len(store.asked) == 1
    finally:
        await fs.close()
