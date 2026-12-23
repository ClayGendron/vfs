"""``add_mcp(credentials=...)``: the shapes it takes, where a credential may be sent, and a static server's header."""

from __future__ import annotations

import asyncio
import logging
import sys
from typing import Any

import pytest

from tests.support.mcp_http import RESOURCE_TEXT, RESOURCE_URI, RecordingServer, status
from vfs import AsyncVirtualFileSystem, Authority, Credential, CredentialRequest
from vfs.credentials import inbound_token
from vfs.mcp_servers import transport as transport_module
from vfs.mcp_servers.pool import INBOUND_TOKEN_DETAIL
from vfs.mcp_servers.snapshot import resource_id_of
from vfs.mcp_servers.transport import validate_add_mcp_args
from vfs.results import ErrorKind

SECRET = "static-secret-4d1e9a"
SYSTEM = Authority.system()
TYPE_WORDS = "credentials takes a Credential or an object with an async get; wrap a token with Credential.bearer"


class _Store:
    async def get(self, request: CredentialRequest) -> Credential | None:
        return None


class _CountingStore:
    def __init__(self) -> None:
        self.asked = 0

    async def get(self, request: CredentialRequest) -> Credential | None:
        self.asked += 1
        return None


class _StoreWithRejected(_Store):
    async def rejected(self, request: CredentialRequest, credential: Credential) -> None:
        return None


class _PlainGet:
    def get(self, request: CredentialRequest) -> Credential | None:
        return None


class _PlainRejected(_Store):
    def rejected(self, request: CredentialRequest, credential: Credential) -> None:
        return None


def _serve(monkeypatch: pytest.MonkeyPatch, server: RecordingServer) -> None:
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)


def test_credentials_takes_three_shapes_and_refuses_a_string() -> None:
    url = "https://maps.example/mcp"
    assert validate_add_mcp_args("m", url).credential is None
    cred = Credential.bearer(SECRET)
    static = validate_add_mcp_args("m", url, credentials=cred)
    assert static.credential is cred and static.store is None
    store = _Store()
    per_caller = validate_add_mcp_args("m", url, credentials=store)
    assert per_caller.store is store and per_caller.credential is None
    assert validate_add_mcp_args("m", url, credentials=_StoreWithRejected()).store is not None
    refused: tuple[Any, ...] = (SECRET, _Store, {"get": None}, _PlainGet(), _PlainRejected(), 7, b"token")
    for value in refused:
        with pytest.raises(TypeError) as caught:
            validate_add_mcp_args("m", url, credentials=value)
        assert str(caught.value) == TYPE_WORDS
        assert SECRET not in str(caught.value)


async def test_a_per_caller_server_is_registered_with_no_request(monkeypatch: pytest.MonkeyPatch) -> None:
    server = RecordingServer()
    _serve(monkeypatch, server)
    store = _CountingStore()
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("mail", "https://mail.example/mcp", credentials=store, caller_connections=4)
        assert fs.mcp_servers() == ("mail",)
        assert server.seen == [] and store.asked == 0
        assert fs._mcp.pools["mail"].size == 4
        with pytest.raises(ValueError, match="already connected"):
            await fs.add_mcp("mail", "https://mail.example/mcp", credentials=store)
        await fs.remove_mcp("mail")
        assert fs.mcp_servers() == () and server.seen == []
    finally:
        await fs.close()


async def test_a_credential_needs_https_or_loopback_and_no_command(monkeypatch: pytest.MonkeyPatch) -> None:
    cred = Credential.bearer(SECRET)
    for url in ("http://maps.example/mcp", "http://10.0.0.1/mcp", "http://127.example/mcp", "http://[::2]:80/mcp"):
        with pytest.raises(ValueError, match="https"):
            validate_add_mcp_args("m", url, credentials=cred)
        with pytest.raises(ValueError, match="https"):
            validate_add_mcp_args("m", url, credentials=_Store())
    for url in (
        "https://maps.example/mcp",
        "http://localhost:8000/mcp",
        "http://LOCALHOST/mcp",
        "http://127.0.0.1:8000/mcp",
        "http://127.9.8.7/mcp",
        "http://[::1]:8000/mcp",
    ):
        assert validate_add_mcp_args("m", url, credentials=cred).credential is cred
    with pytest.raises(ValueError, match="command takes none"):
        validate_add_mcp_args("m", [sys.executable, "-c", "pass"], credentials=cred)

    started: list[Any] = []
    monkeypatch.setattr(transport_module.shutil, "which", lambda exe: started.append(exe))
    fs = AsyncVirtualFileSystem()
    try:
        with pytest.raises(ValueError):
            await fs.add_mcp("m", "http://maps.example/mcp", credentials=cred)
        with pytest.raises(ValueError):
            await fs.add_mcp("m", [sys.executable, "-c", "pass"], credentials=cred)
        assert started == []
        assert fs.mcp_servers() == ()
        assert fs._mcp._reserving == {}
    finally:
        await fs.close()


def test_caller_connections_refuses_a_bool_a_float_zero_and_a_value_with_no_store() -> None:
    url = "https://mail.example/mcp"
    for value in (True, 1.5, "3"):
        with pytest.raises(TypeError):
            validate_add_mcp_args("m", url, credentials=_Store(), caller_connections=value)
    for value in (0, -1):
        with pytest.raises(ValueError):
            validate_add_mcp_args("m", url, credentials=_Store(), caller_connections=value)
    with pytest.raises(ValueError, match="store alone"):
        validate_add_mcp_args("m", url, caller_connections=4)
    with pytest.raises(ValueError, match="store alone"):
        validate_add_mcp_args("m", url, credentials=Credential.bearer(SECRET), caller_connections=4)
    assert validate_add_mcp_args("m", url, credentials=_Store(), caller_connections=3).caller_connections == 3
    assert validate_add_mcp_args("m", url, credentials=_Store()).caller_connections is None


async def test_a_static_credential_is_on_every_request(monkeypatch: pytest.MonkeyPatch) -> None:
    server = RecordingServer(tool_pages=2)
    _serve(monkeypatch, server)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", credentials=Credential.bearer(SECRET))
        called = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
        assert called.success, called.errors
        body = await fs.read(f"/mcp/maps/resources/{resource_id_of(RESOURCE_URI)}", authority=SYSTEM)
        assert body.one().content == RESOURCE_TEXT
        await fs.remove_mcp("maps")
    finally:
        await fs.close()
    rpcs = {seen.rpc for seen in server.seen}
    assert {"initialize", "tools/list", "resources/list", "tools/call", "resources/read"} <= rpcs
    assert len(server.rpc_seen("tools/list")) == 2
    assert [seen.method for seen in server.seen if seen.method == "DELETE"] == ["DELETE"]
    for seen in server.seen:
        assert seen.headers.get("authorization") == f"Bearer {SECRET}", seen


async def test_a_static_server_that_refuses_its_credential_raises_at_add(monkeypatch: pytest.MonkeyPatch) -> None:
    for refused_at in ("initialize", "tools/list"):
        server = RecordingServer()
        server.override[refused_at] = status(401)
        _serve(monkeypatch, server)
        fs = AsyncVirtualFileSystem()
        try:
            with pytest.raises(ConnectionError) as caught:
                await fs.add_mcp("maps", "https://maps.example/mcp", credentials=Credential.bearer(SECRET))
            assert str(caught.value) == "maps: refused the credential it was connected with"
            assert caught.value.__cause__ is None
            assert SECRET not in str(caught.value)
            assert fs.mcp_servers() == ()
        finally:
            await fs.close()
    server = RecordingServer()
    server.override["initialize"] = status(401)
    _serve(monkeypatch, server)
    fs = AsyncVirtualFileSystem()
    try:
        with pytest.raises(ConnectionError, match="could not be reached"):
            await fs.add_mcp("maps", "https://maps.example/mcp")
    finally:
        await fs.close()


async def test_a_static_servers_credential_that_is_the_callers_own_token_is_not_sent(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    server = RecordingServer()
    _serve(monkeypatch, server)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", credentials=Credential.bearer(SECRET), list_floor_ms=0)
        # The client opens its listening GET again on its own clock; only a request with a method is a call sent.
        sent_before = [seen for seen in server.seen if seen.rpc]
        body_path = f"/mcp/maps/resources/{resource_id_of(RESOURCE_URI)}"
        with caplog.at_level(logging.WARNING, logger="vfs.mcp_servers.pool"), inbound_token(SECRET):
            called = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
            read = await fs.read(body_path, authority=SYSTEM)
            listed = await fs.ls("/mcp/maps/tools", authority=SYSTEM)
        assert (called.exit_code, called.errors[0].kind) == (126, ErrorKind.unavailable)
        assert called.errors[0].message.endswith(INBOUND_TOKEN_DETAIL)
        assert read.errors[0].kind == ErrorKind.unavailable
        assert listed.success
        await asyncio.sleep(0.05)
        assert [seen for seen in server.seen if seen.rpc] == sent_before
        records = [r for r in caplog.records if r.name == "vfs.mcp_servers.pool"]
        assert all("maps" in r.getMessage() and SECRET not in r.getMessage() for r in records)
        assert len(records) == 2, "one warning for the refused call and one for the refused read, none for the ls"
        with inbound_token("another-token"):
            assert (await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)).success
        assert (await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)).success
        assert len(server.rpc_seen("tools/call")) == 2
    finally:
        await fs.close()
