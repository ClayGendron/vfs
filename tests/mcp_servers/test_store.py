"""When the host's store is asked for a caller's credential, with what, and what each of its answers ends in."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx2
import pytest
from sqlalchemy import select

from tests.support.mcp_http import RESOURCE_TEXT, RESOURCE_URI, RecordingServer, StandingStream, status
from tests.support.per_caller import CountingStore, bearers, token_for
from vfs import AsyncVirtualFileSystem, Authority, Credential, Principal
from vfs.mcp_servers import pool as pool_module
from vfs.mcp_servers import transport as transport_module
from vfs.mcp_servers.pool import (
    CALLER_REFUSED_DETAIL,
    MCP_CALLER_IDLE_MS,
    NO_CREDENTIAL_DETAIL,
    STORE_FAILED_DETAIL,
    STORE_TIMEOUT_DETAIL,
)
from vfs.mcp_servers.snapshot import resource_id_of
from vfs.mcp_servers.transport import CREDENTIAL_REFUSED_PHRASE
from vfs.results import ErrorKind

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BEN = Authority.of(Principal("ben"))
URL = "https://Mail.Example/mcp?tenant=7"
RESOURCE = "https://mail.example/mcp?tenant=7"
TOOL = "/mcp/mail/tools/act"
BODY = f"/mcp/mail/resources/{resource_id_of(RESOURCE_URI)}"
PLANTED = "planted-store-words-5c1b"


async def _mail(monkeypatch: pytest.MonkeyPatch, store: Any) -> tuple[AsyncVirtualFileSystem, RecordingServer]:
    server = RecordingServer()
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("mail", URL, credentials=store)
    return fs, server


async def _claims(fs: AsyncVirtualFileSystem) -> list[dict[str, Any]]:
    claims = fs._kernel_store.tables.call_claims

    async def _read(tx: Any) -> list[dict[str, Any]]:
        res = await tx.execute(select(claims))
        return [dict(row) for row in res.mappings().all()]

    return await fs._kernel_store.query(_read)


async def test_the_store_is_asked_once_a_call_and_once_a_body(monkeypatch: pytest.MonkeyPatch) -> None:
    store = CountingStore()
    fs, server = await _mail(monkeypatch, store)
    try:
        first = await fs.exec(TOOL, authority=ANN)
        assert first.success, first.errors
        assert len(store.asked) == 1, "a call that opens asks once, and the one answer serves both"
        second = await fs.exec(TOOL, authority=ANN)
        assert second.success and len(store.asked) == 2
        body = await fs.read(BODY, authority=ANN)
        assert body.one().content == RESOURCE_TEXT and len(store.asked) == 3
        assert (await fs.stat(TOOL, authority=ANN)).success and len(store.asked) == 3
        for request in store.asked:
            assert (request.server, request.resource, request.authority) == ("mail", RESOURCE, ANN)
        assert set(bearers(server, "tools/call")) == {token_for(ANN)}
        assert set(bearers(server, "resources/read")) == {token_for(ANN)}
    finally:
        await fs.close()


async def test_a_walk_and_a_listing_from_above_ask_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    store = CountingStore()
    fs, _server = await _mail(monkeypatch, store)
    try:
        assert (await fs.stat(TOOL, authority=ANN)).success
        asked = len(store.asked)
        listed = await fs.ls("/mcp", authority=ANN)
        assert listed.success
        await fs.ls("/mcp", authority=BEN)
        owner = fs._mcp.pools["mail"].live_owner(ANN)
        assert owner is not None and await owner.walk_now()
        assert len(store.asked) == asked
    finally:
        await fs.close()


async def test_each_answer_has_one_end(monkeypatch: pytest.MonkeyPatch) -> None:
    rows: list[tuple[CountingStore, ErrorKind, int, str]] = [
        (CountingStore(none_for={"ann"}), ErrorKind.permission_denied, 126, NO_CREDENTIAL_DETAIL),
        (CountingStore(raises=RuntimeError(PLANTED)), ErrorKind.unavailable, 126, STORE_FAILED_DETAIL),
        (CountingStore(answers=PLANTED), ErrorKind.unavailable, 126, STORE_FAILED_DETAIL),
        (CountingStore(hold=asyncio.Event()), ErrorKind.timeout, 124, STORE_TIMEOUT_DETAIL),
    ]
    for store, kind, exit_code, words in rows:
        fs, server = await _mail(monkeypatch, store)
        monkeypatch.setattr(fs, "shell_deadline_ms", lambda: 200)
        try:
            called = await fs.exec(TOOL, authority=ANN)
            assert (called.exit_code, called.errors[0].kind) == (exit_code, kind)
            assert called.errors[0].message.endswith(words)
            assert PLANTED not in str(called.errors)
            assert server.seen == [] and await _claims(fs) == []
            read = await fs.read(BODY, authority=ANN)
            assert read.errors[0].kind == kind and server.seen == []
        finally:
            await fs.close()


async def test_a_store_that_raises_logs_the_type_and_no_word(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    fs, _server = await _mail(monkeypatch, CountingStore(raises=LookupError(PLANTED)))
    try:
        called = await fs.exec(TOOL, authority=ANN)
        assert called.errors[0].kind == ErrorKind.unavailable
        warnings = [r for r in caplog.records if r.name == "vfs.mcp_servers.pool" and r.levelno == logging.WARNING]
        assert len(warnings) == 1
        assert "mail" in warnings[0].getMessage() and "LookupError" in warnings[0].getMessage()
        assert all(PLANTED not in record.getMessage() for record in caplog.records)
        assert all(record.exc_info is None for record in caplog.records)
    finally:
        await fs.close()


async def test_none_closes_that_callers_connection_and_no_others(monkeypatch: pytest.MonkeyPatch) -> None:
    store = CountingStore()
    fs, server = await _mail(monkeypatch, store)
    try:
        assert (await fs.exec(TOOL, authority=ANN)).success
        assert (await fs.exec(TOOL, authority=BEN)).success
        pool = fs._mcp.pools["mail"]
        ann_owner = pool.live_owner(ANN)
        assert ann_owner is not None and pool.held() == 2
        store.none_for = {"ann"}
        body = await fs.read(BODY, authority=ANN)
        assert body.errors[0].kind == ErrorKind.permission_denied
        assert server.rpc_seen("resources/read") == []
        refused = await fs.exec(TOOL, authority=ANN)
        assert refused.errors[0].kind == ErrorKind.permission_denied
        for _ in range(200):
            if ann_owner.is_done:
                break
            await asyncio.sleep(0.01)
        assert ann_owner.is_done and pool.live_owner(ANN) is None
        assert [seen for seen in server.seen if seen.method == "DELETE"] == [], "no closing request"
        assert pool.live_owner(BEN) is not None and pool.held() == 1
        assert (await fs.exec(TOOL, authority=BEN)).success
    finally:
        await fs.close()


def _rejected(store: CountingStore) -> list[str]:
    return [token_for(request.authority) for request, _credential in store.rejected_with]


async def _until(predicate: Any) -> None:
    for _ in range(300):
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the pool did not settle")


async def test_a_refused_credential_is_reported_to_the_store_once(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # A 401 on a call's own send: the caller is refused, the store told once, and nothing is sent again.
    store = CountingStore()
    fs, server = await _mail(monkeypatch, store)
    try:
        assert (await fs.exec(TOOL, authority=ANN)).success
        pool = fs._mcp.pools["mail"]
        owner = pool.live_owner(ANN)
        server.override["tools/call"] = _refuse_token(token_for(ANN))
        refused = await fs.exec(TOOL, authority=ANN)
        assert (refused.exit_code, refused.errors[0].kind) == (126, ErrorKind.permission_denied)
        assert refused.errors[0].message.endswith(CALLER_REFUSED_DETAIL)
        assert len(store.rejected_with) == 1
        request, credential = store.rejected_with[0]
        assert request is store.asked[-1] and credential is store.answered[-1], (
            "the objects get was asked with and answered"
        )
        assert [row["answered_at"] is not None for row in await _claims(fs)] == [True, True], "settled"
        assert owner is not None and pool.live_owner(ANN) is None and pool.held() >= 1
        await _until(lambda: owner.is_done)
        assert [seen for seen in server.seen if seen.method == "DELETE"] == [], "no closing request"
        asked, calls = len(store.asked), len(server.rpc_seen("tools/call"))
        again = await fs.exec(TOOL, authority=ANN)
        assert again.errors[0].message.endswith(CALLER_REFUSED_DETAIL), "held off until the caller's instant"
        assert (len(store.asked), len(server.rpc_seen("tools/call"))) == (asked, calls)
        assert len(store.rejected_with) == 1
        assert (await fs.exec(TOOL, authority=BEN)).success, "another caller is not held"
    finally:
        await fs.close()

    # A 401 on a read of a body is the same answer, and the same one notice.
    store = CountingStore()
    fs, server = await _mail(monkeypatch, store)
    try:
        assert (await fs.exec(TOOL, authority=ANN)).success
        server.override["resources/read"] = status(401)
        read = await fs.read(BODY, authority=ANN)
        assert read.errors[0].kind == ErrorKind.permission_denied
        assert read.errors[0].message.endswith(CALLER_REFUSED_DETAIL)
        assert len(store.rejected_with) == 1 and store.rejected_with[0][1] is store.answered[-1]
        assert store.rejected_with[0][0] is store.asked[-1]
    finally:
        await fs.close()

    # A 403 is the server's own refusal: no notice, and the connection stands.
    store = CountingStore()
    fs, server = await _mail(monkeypatch, store)
    try:
        assert (await fs.exec(TOOL, authority=ANN)).success
        standing = fs._mcp.pools["mail"].live_owner(ANN)
        server.override["tools/call"] = status(403)
        forbidden = await fs.exec(TOOL, authority=ANN)
        assert not forbidden.success and not forbidden.errors[0].message.endswith(CALLER_REFUSED_DETAIL)
        assert store.rejected_with == []
        assert standing is not None and fs._mcp.pools["mail"].live_owner(ANN) is standing
    finally:
        await fs.close()

    # A store whose rejected raises: the answer is the 401's, and one record names the type alone.
    caplog.set_level(logging.DEBUG)
    store = CountingStore()
    fs, server = await _mail(monkeypatch, store)

    async def _raises(request: Any, credential: Any) -> None:
        raise LookupError(PLANTED)

    monkeypatch.setattr(store, "rejected", _raises)
    try:
        assert (await fs.exec(TOOL, authority=ANN)).success
        server.override["tools/call"] = status(401)
        refused = await fs.exec(TOOL, authority=ANN)
        assert refused.errors[0].message.endswith(CALLER_REFUSED_DETAIL)
        warned = [r for r in caplog.records if r.name == "vfs.mcp_servers.pool" and "LookupError" in r.getMessage()]
        assert len(warned) == 1
        assert all(PLANTED not in record.getMessage() for record in caplog.records)
    finally:
        await fs.close()


async def test_a_batch_after_a_refused_credential_asks_the_store_no_more(monkeypatch: pytest.MonkeyPatch) -> None:
    # Every body of the batch after the 401 is answered the caller's refusal, and the store is asked once.
    store = CountingStore()
    fs, server = await _mail(monkeypatch, store)
    try:
        assert (await fs.exec(TOOL, authority=ANN)).success
        server.override["resources/read"] = status(401)
        asked = len(store.asked)
        result = await fs.read(paths=[BODY] * 5, authority=ANN)
        assert len(store.asked) - asked == 1
        assert len(server.rpc_seen("resources/read")) == 1
        assert len(store.rejected_with) == 1
        # Equal errors of one path are one; a lost connection would be a second.
        assert {(error.kind, error.message.endswith(CALLER_REFUSED_DETAIL)) for error in result.errors} == {
            (ErrorKind.permission_denied, True)
        }
    finally:
        await fs.close()


async def test_a_store_that_forgets_a_refused_token_answers_the_next(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [1_000.0]
    monkeypatch.setattr(pool_module, "_now", lambda: clock[0])
    store = _ForgettingStore()
    fs, server = await _mail(monkeypatch, store)
    try:
        assert (await fs.exec(TOOL, authority=ANN)).success
        server.override["tools/call"] = _refuse_token("first")
        refused = await fs.exec(TOOL, authority=ANN)
        assert refused.errors[0].message.endswith(CALLER_REFUSED_DETAIL)
        assert [cred is store.answered[-1] for _request, cred in store.rejected_with] == [True]
        clock[0] += 0.25
        answered = await fs.exec(TOOL, authority=ANN)
        assert answered.success, "the first operation after the instant asks the store and is answered"
        assert bearers(server, "tools/call")[-1] == "second" and bearers(server, "initialize")[-1] == "second"
    finally:
        await fs.close()

    # A store that returns the refused token again is told at that operation's open.
    clock[0] = 1_000.0
    store = _ForgettingStore(forgets=False)
    fs, server = await _mail(monkeypatch, store)
    try:
        assert (await fs.exec(TOOL, authority=ANN)).success
        server.override["tools/call"] = _refuse_token("first")
        server.override["initialize"] = _refuse_token("first")
        assert (await fs.exec(TOOL, authority=ANN)).errors[0].message.endswith(CALLER_REFUSED_DETAIL)
        clock[0] += 0.25
        reopened = await fs.exec(TOOL, authority=ANN)
        assert reopened.errors[0].message.endswith(CALLER_REFUSED_DETAIL)
        assert len(store.rejected_with) == 2, "told at the send, and again at the open"
        assert bearers(server, "initialize")[-1] == "first"
    finally:
        await fs.close()


class _ForgettingStore(CountingStore):
    """A store that answers ``first`` until told it was refused, and ``second`` after, where it forgets."""

    def __init__(self, *, forgets: bool = True) -> None:
        super().__init__()
        self.forgets = forgets
        self.token = "first"

    async def get(self, request: Any) -> Credential:
        self.asked.append(request)
        made = Credential.bearer(self.token)
        self.answered.append(made)
        return made

    async def rejected(self, request: Any, credential: Credential) -> None:
        self.rejected_with.append((request, credential))
        if self.forgets:
            self.token = "second"


def _refuse_token(token: str) -> Any:
    def _answer(request: httpx2.Request, body: Any) -> httpx2.Response | None:
        if request.headers.get("authorization") == f"Bearer {token}":
            return httpx2.Response(401, request=request)
        return None

    return _answer


class _ExpiringStore(CountingStore):
    """A store that answers ``old`` until the token expires and ``new`` after."""

    def __init__(self) -> None:
        super().__init__()
        self.expired = False

    async def get(self, request: Any) -> Credential:
        self.asked.append(request)
        made = Credential.bearer("new" if self.expired else "old")
        self.answered.append(made)
        return made


async def test_a_token_that_expired_refuses_no_caller(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [1_000.0]
    monkeypatch.setattr(pool_module, "_now", lambda: clock[0])
    store = _ExpiringStore()
    server = RecordingServer()
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("mail", URL, credentials=store, list_floor_ms=0)
    try:
        # A walk nobody waits on carries the expired token: it ends the connection and refuses no one.
        assert (await fs.exec(TOOL, authority=ANN)).success
        pool = fs._mcp.pools["mail"]
        owner = pool.live_owner(ANN)
        assert owner is not None
        store.expired = True
        for rpc in ("tools/list", "tools/call", "resources/read", "initialize"):
            server.override[rpc] = _refuse_token("old")
        owner.maybe_refresh()
        await _until(lambda: pool.live_owner(ANN) is None)
        listed = await fs.ls("/mcp/mail/tools", authority=ANN)
        assert listed.success, "the next operation asks the store and opens"
        assert bearers(server, "initialize")[-1] == "new"

        # An exec whose walk is due carries its own answer, so its walk is not refused.
        assert (await fs.exec(TOOL, authority=ANN)).success
        assert bearers(server, "tools/list")[-1] == "new"

        # A return after the idle bound opens again with what the store answers now.
        store.expired = False
        server.override.clear()
        assert (await fs.exec(TOOL, authority=BEN)).success
        store.expired = True
        for rpc in ("tools/list", "tools/call", "resources/read", "initialize"):
            server.override[rpc] = _refuse_token("old")
        clock[0] += MCP_CALLER_IDLE_MS / 1000.0
        returned = await fs.exec(TOOL, authority=BEN)
        assert returned.success
        assert store.rejected_with == [], "no caller was refused for a token that merely expired"
    finally:
        await fs.close()

    # A standing stream answered 401 once the connection is live ends it with nothing sent again.
    clock[0] = 1_000.0
    store = _ExpiringStore()
    server, stream = RecordingServer(), StandingStream()
    server.override["GET"] = stream
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("mail", URL, credentials=store)
    try:
        assert (await fs.exec(TOOL, authority=ANN)).success
        pool = fs._mcp.pools["mail"]
        owner = pool.live_owner(ANN)
        assert owner is not None
        await _until(lambda: stream.opened == 1)
        store.expired, stream.refuse = True, "old"
        stream.release.set()
        await _until(lambda: owner.is_done)
        stream.release = asyncio.Event()
        assert stream.refused == ["old"], "the refused credential reached the stream's GET once"
        assert [seen for seen in server.seen if seen.method == "DELETE"] == [], "no closing request"
        assert pool.live_owner(ANN) is None
        asked = len(store.asked)
        assert (await fs.exec(TOOL, authority=ANN)).success, "no instant: the next operation asks and opens"
        assert len(store.asked) == asked + 1 and bearers(server, "initialize")[-1] == "new"
        assert store.rejected_with == [] and stream.refused == ["old"]
    finally:
        await fs.close()

    # The same 401 on a static server's stream breaks the connection and answers no caller.
    server, stream = RecordingServer(), StandingStream()
    server.override["GET"] = stream
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("maps", URL, credentials=Credential.bearer("fixed"))
    try:
        owner = fs._mcp.servers["maps"]
        await _until(lambda: stream.opened == 1)
        stream.refuse = "fixed"
        stream.release.set()
        await _until(lambda: not owner.is_connected)
        stream.release = asyncio.Event()
        await asyncio.sleep(0.05)
        assert stream.refused == ["fixed"] and not owner.is_done
        stream.refuse = None
        refused_generation = owner._generation
        assert (await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)).success, "a later operation reconnects"
        # A refusal of an earlier connection's stream stops nothing of the one now live.
        owner._on_stream_refused(refused_generation)
        assert owner.is_connected and owner.carrier is not None and not owner.carrier.stopped
    finally:
        await fs.close()

    # A stream refused while the connection opens fails the open, as a 401 to the open would.
    server, stream = _ListsAfterTheStream(), StandingStream(refuse="fixed")
    server.stream = stream
    server.override["GET"] = stream
    fs = AsyncVirtualFileSystem()
    try:
        with pytest.raises(ConnectionError, match=CREDENTIAL_REFUSED_PHRASE):
            await fs.add_mcp("maps", URL, credentials=Credential.bearer("fixed"))
        assert stream.refused == ["fixed"]
    finally:
        await fs.close()
    store = CountingStore()
    server, stream = _ListsAfterTheStream(), StandingStream(refuse=token_for(ANN))
    server.stream = stream
    server.override["GET"] = stream
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("mail", URL, credentials=store)
    try:
        opened = await fs.exec(TOOL, authority=ANN)
        assert (opened.exit_code, opened.errors[0].kind) == (126, ErrorKind.permission_denied)
        assert opened.errors[0].message.endswith(CALLER_REFUSED_DETAIL)
        assert stream.refused == [token_for(ANN)] and server.rpc_seen("tools/call") == []
        # The stream carried the open's own credential while the open waited, so the open is refused.
        assert len(store.rejected_with) == 1 and store.rejected_with[0][0] is store.asked[-1]
        assert store.rejected_with[0][1] is store.answered[-1]
    finally:
        await fs.close()


class _ListsAfterTheStream(RecordingServer):
    """A server that answers ``tools/list`` only once its standing stream has refused a GET."""

    def __init__(self) -> None:
        super().__init__()
        self.stream = StandingStream()

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST" and b'"tools/list"' in await request.aread():
            await _until(lambda: bool(self.stream.refused))
        return await super().handle_async_request(request)
