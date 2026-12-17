"""A connection to an ``https`` server follows the proxy the environment names; an ``http`` one stays direct."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import traceback
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import httpx2
import pytest

from tests.support.mcp_http import RecordingServer, serve_on_loopback
from vfs import AsyncVirtualFileSystem, Authority, Credential
from vfs.mcp_servers import transport as transport_module
from vfs.mcp_servers.snapshot import MCP_FRAME_BYTES
from vfs.results import ErrorKind

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator

SECRET = "call-secret-5d1f0a"
PROXY_PASSWORD = "proxy-pass-7c3e19"
SYSTEM = Authority.system()
# Every spelling of the variables the HTTP library reads, cleared before each test sets its own.
_PROXY_VARIABLES = ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "NO_PROXY")


@dataclass(eq=False)
class ProxyDouble:
    """A proxy on loopback that counts each tunnel request and keeps what crosses inside an answered tunnel."""

    answer: bytes = b"HTTP/1.1 200 Connection established\r\n\r\n"
    tunnels: list[str] = field(default_factory=list)
    heads: list[dict[str, str]] = field(default_factory=list)
    inside: bytearray = field(default_factory=bytearray)

    async def _one(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1").split("\r\n")
            self.tunnels.append(head[0])
            self.heads.append(
                {name.lower(): value for name, _, value in (line.partition(": ") for line in head[1:] if line)}
            )
            writer.write(self.answer)
            await writer.drain()
            if self.answer.startswith(b"HTTP/1.1 200"):
                with contextlib.suppress(TimeoutError):
                    self.inside.extend(await asyncio.wait_for(reader.read(65_536), timeout=2.0))
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()


@contextlib.asynccontextmanager
async def _proxy_on_loopback(double: ProxyDouble, *, user: str | None = None) -> AsyncGenerator[str]:
    listening = await asyncio.start_server(double._one, "127.0.0.1", 0)
    port = listening.sockets[0].getsockname()[1]
    userinfo = "" if user is None else f"{user}:{PROXY_PASSWORD}@"
    try:
        yield f"http://{userinfo}127.0.0.1:{port}"
    finally:
        listening.close()
        await listening.wait_closed()


def _environment(monkeypatch: pytest.MonkeyPatch, **values: str) -> None:
    """Clear every proxy variable in both cases, then set *values* (``HTTPS_PROXY=...``) as given."""
    for name in _PROXY_VARIABLES:
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    for name, value in values.items():
        monkeypatch.setenv(name, value)


# ---------------------------------------------------------------------------
# Decisions: https follows the proxy, http stays direct
# ---------------------------------------------------------------------------


async def test_an_https_connection_sends_one_tunnel_request_and_no_header_of_the_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    double = ProxyDouble()
    async with _proxy_on_loopback(double) as proxy:
        _environment(monkeypatch, HTTPS_PROXY=proxy)
        fs = AsyncVirtualFileSystem()
        try:
            with pytest.raises(ConnectionError):
                await fs.add_mcp("maps", "https://maps.example.test/mcp", credentials=Credential.bearer(SECRET))
        finally:
            await fs.close()
    assert double.tunnels == ["CONNECT maps.example.test:443 HTTP/1.1"]
    (head,) = double.heads
    assert "authorization" not in head
    assert SECRET not in repr(head)
    assert double.inside, "the client sent nothing inside the tunnel"
    assert SECRET.encode() not in double.inside


async def test_an_http_connection_stays_direct_with_the_proxy_named(monkeypatch: pytest.MonkeyPatch) -> None:
    double = ProxyDouble()
    server = RecordingServer()
    async with _proxy_on_loopback(double) as proxy, serve_on_loopback(server) as url:
        _environment(monkeypatch, HTTPS_PROXY=proxy, HTTP_PROXY=proxy, ALL_PROXY=proxy)
        fs = AsyncVirtualFileSystem()
        try:
            await fs.add_mcp("maps", url, credentials=Credential.bearer(SECRET))
            called = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
            assert called.success, called.errors
        finally:
            await fs.close()
    assert double.tunnels == []
    assert server.rpc_seen("tools/call")


async def test_no_proxy_exempts_a_host(monkeypatch: pytest.MonkeyPatch) -> None:
    double = ProxyDouble()
    async with _proxy_on_loopback(double) as proxy:
        _environment(monkeypatch, HTTPS_PROXY=proxy, NO_PROXY="maps.example.test")
        fs = AsyncVirtualFileSystem()
        try:
            with pytest.raises(ConnectionError) as refused:
                await fs.add_mcp("maps", "https://maps.example.test:9/mcp")
        finally:
            await fs.close()
    assert str(refused.value) == "maps: could not be reached"
    assert double.tunnels == []


# ---------------------------------------------------------------------------
# Choices: a refused tunnel, the proxy's credential, the bounds
# ---------------------------------------------------------------------------


async def test_a_refused_tunnel_is_answered_as_a_server_that_cannot_be_reached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    double = ProxyDouble(answer=b"HTTP/1.1 403 Forbidden\r\ncontent-length: 0\r\n\r\n")
    async with _proxy_on_loopback(double) as proxy:
        _environment(monkeypatch, HTTPS_PROXY=proxy)
        fs = AsyncVirtualFileSystem()
        try:
            with pytest.raises(ConnectionError) as refused:
                await fs.add_mcp("maps", "https://maps.example.test/mcp")
        finally:
            await fs.close()
    assert len(double.tunnels) == 1
    assert str(refused.value) == "maps: could not be reached"
    assert refused.value.__cause__ is None and refused.value.__suppress_context__


async def test_the_proxys_own_credential_is_never_logged_or_shown(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    double = ProxyDouble(answer=b"HTTP/1.1 407 Proxy Authentication Required\r\ncontent-length: 0\r\n\r\n")
    caplog.set_level(logging.DEBUG)
    async with _proxy_on_loopback(double, user="agent") as proxy:
        _environment(monkeypatch, HTTPS_PROXY=proxy)
        fs = AsyncVirtualFileSystem()
        try:
            with pytest.raises(ConnectionError) as refused:
                await fs.add_mcp("maps", "https://maps.example.test/mcp")
        finally:
            await fs.close()
    (head,) = double.heads
    assert head["proxy-authorization"].startswith("Basic ")
    shown = "".join(traceback.format_exception(refused.value)) + repr(refused.value) + str(refused.value)
    assert PROXY_PASSWORD not in shown
    assert PROXY_PASSWORD not in caplog.text
    assert caplog.records, "no record was captured, so the check above proves nothing"


async def test_the_bounds_of_a_connection_hold_through_the_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    far_side = RecordingServer()

    def _oversized(request: httpx2.Request, _body: Any) -> httpx2.Response:
        async def _events() -> AsyncIterator[bytes]:
            yield b"event: message\ndata: "
            for _ in range(MCP_FRAME_BYTES // 1_048_576 + 2):
                yield b"x" * 1_048_576
            yield b"\n\n"

        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=_events(), request=request)

    far_side.override["tools/call"] = _oversized
    legs: list[str] = []

    def _leg(proxy_url: str) -> RecordingServer:
        legs.append(proxy_url)
        return far_side

    monkeypatch.setattr(transport_module, "build_proxy_transport", _leg)
    _environment(monkeypatch, HTTPS_PROXY="http://proxy.example.test:3128")
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example.test/mcp", credentials=Credential.bearer(SECRET))
        called = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
    finally:
        await fs.close()
    assert legs == ["http://proxy.example.test:3128"]
    assert (called.exit_code, called.errors[0].kind) == (137, ErrorKind.budget_exhausted)
    assert far_side.rpc_seen("tools/call")


# ---------------------------------------------------------------------------
# The environment, read as the HTTP library reads it
# ---------------------------------------------------------------------------


async def test_the_environment_is_read_as_the_http_library_reads_it(monkeypatch: pytest.MonkeyPatch) -> None:
    legs: list[str] = []

    class _Leg(httpx2.AsyncBaseTransport):
        def __init__(self, proxy_url: str) -> None:
            legs.append(proxy_url)

        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            return httpx2.Response(200, request=request)

    monkeypatch.setattr(transport_module, "build_proxy_transport", _Leg)

    async def _routed(url: str) -> list[str]:
        legs.clear()
        transport = transport_module.build_http_transport()
        try:
            assert not isinstance(transport, httpx2.AsyncHTTPTransport)
            with contextlib.suppress(httpx2.ConnectError):
                await transport.handle_async_request(httpx2.Request("GET", url))
        finally:
            await transport.aclose()
        return list(legs)

    _environment(monkeypatch)
    assert isinstance(transport_module.build_http_transport(), httpx2.AsyncHTTPTransport)
    _environment(monkeypatch, HTTP_PROXY="http://plain.test:1")
    assert isinstance(transport_module.build_http_transport(), httpx2.AsyncHTTPTransport)
    _environment(monkeypatch, HTTPS_PROXY="http://tls.test:1")
    assert await _routed("https://maps.example.test/mcp") == ["http://tls.test:1"]
    _environment(monkeypatch, ALL_PROXY="http://every.test:1")
    assert await _routed("https://maps.example.test/mcp") == ["http://every.test:1"]
    _environment(monkeypatch, HTTPS_PROXY="tls.test:1")
    assert await _routed("https://maps.example.test/mcp") == ["http://tls.test:1"]
    _environment(monkeypatch, HTTPS_PROXY="http://tls.test:1", ALL_PROXY="http://every.test:1")
    assert await _routed("https://maps.example.test/mcp") == ["http://tls.test:1"]
    _environment(monkeypatch, HTTPS_PROXY="http://tls.test:1", NO_PROXY=".example.test")
    assert await _routed("https://maps.example.test/mcp") == []
    assert await _routed("https://elsewhere.test/mcp") == ["http://tls.test:1"]
    _environment(monkeypatch, HTTPS_PROXY="http://tls.test:1", NO_PROXY="*")
    assert isinstance(transport_module.build_http_transport(), httpx2.AsyncHTTPTransport)
    _environment(monkeypatch, HTTPS_PROXY="http://tls.test:1", HTTP_PROXY="http://plain.test:1")
    assert await _routed("http://127.0.0.1:9/mcp") == []
