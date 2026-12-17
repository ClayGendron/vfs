"""When the host's store is asked for a caller's credential, with what, and what each of its answers ends in."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from tests.support.mcp_http import RESOURCE_TEXT, RESOURCE_URI, RecordingServer
from tests.support.per_caller import CountingStore, bearers, token_for
from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.mcp_servers import transport as transport_module
from vfs.mcp_servers.pool import NO_CREDENTIAL_DETAIL, STORE_FAILED_DETAIL, STORE_TIMEOUT_DETAIL
from vfs.mcp_servers.snapshot import resource_id_of
from vfs.results import ErrorKind

if TYPE_CHECKING:
    import pytest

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
