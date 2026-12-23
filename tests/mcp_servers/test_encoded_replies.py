"""A reply sent under a content-encoding is judged by what it says, and one that cannot be decoded breaks nothing."""

from __future__ import annotations

import gzip
import json
import zlib
from typing import TYPE_CHECKING, Any

import httpx2
import pytest

from tests.mcp_servers.test_call import _claims
from tests.support.mcp_http import RESOURCE_URI, RecordingServer, error
from vfs import AsyncVirtualFileSystem, Authority
from vfs.mcp_servers import transport as transport_module
from vfs.mcp_servers.snapshot import resource_id_of
from vfs.results import ErrorKind

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

SYSTEM = Authority.system()
CALL = "/mcp/maps/tools/act"
READ = f"/mcp/maps/resources/{resource_id_of(RESOURCE_URI)}"
JSON = "application/json"
SSE = "text/event-stream"
# The four ways a server answers a JSON-RPC error over HTTP: the status and the content type.
SHAPES = [(200, JSON), (400, JSON), (404, JSON), (200, SSE)]
_ENCODERS: dict[str, Callable[[bytes], bytes]] = {
    "gzip": gzip.compress,
    "deflate": zlib.compress,
    "deflate, gzip": lambda body: gzip.compress(zlib.compress(body)),
}
# A header and a body the client cannot decode: a coding it does not know, one of two it does not, and a broken gzip.
UNDECODABLE = {
    "unknown": ("x-unknown", b"\x1b\x02\x80opaque"),
    "half-known": ("x-unknown, gzip", gzip.compress(b"opaque")),
    "broken": ("gzip", gzip.compress(b"a reply")[:10] + b"\xff\xff\xff\xff"),
}


class _Bytes(httpx2.AsyncByteStream):
    """One body sent as it is, which the HTTP library decodes only as it is read."""

    def __init__(self, body: bytes) -> None:
        self._body = body

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self._body


def _reply(request: httpx2.Request, status: int, media_type: str, encoding: str | None, body: bytes) -> httpx2.Response:
    headers = {"content-type": media_type}
    if encoding is not None:
        headers |= {"content-encoding": encoding, "content-length": str(len(body))}
    return httpx2.Response(status, headers=headers, stream=_Bytes(body), request=request)


def _refusal(req_id: Any, media_type: str) -> bytes:
    payload = json.dumps(error(req_id, -32602, "bad argument x")).encode()
    return b"event: message\ndata: " + payload + b"\n\n" if media_type == SSE else payload


async def _connected(monkeypatch: pytest.MonkeyPatch, server: RecordingServer) -> AsyncVirtualFileSystem:
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("maps", "https://maps.example/mcp")
    return fs


async def _settled(fs: AsyncVirtualFileSystem) -> list[bool]:
    """Whether each call's claim holds an answer."""
    return [row["answered_at"] is not None for row in await _claims(fs)]


# ---------------------------------------------------------------------------
# A reply the client can decode
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("status", "media_type"), SHAPES)
async def test_a_server_that_would_compress_is_asked_not_to(
    status: int, media_type: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = RecordingServer()
    encodings: list[str | None] = []

    def _answer(request: httpx2.Request, body: Any) -> httpx2.Response:
        encoding = "gzip" if "gzip" in request.headers.get("accept-encoding", "") else None
        encodings.append(encoding)
        said = _refusal(body["id"], media_type)
        return _reply(request, status, media_type, encoding, said if encoding is None else gzip.compress(said))

    server.override["tools/call"] = _answer
    fs = await _connected(monkeypatch, server)
    try:
        called = await fs.exec(CALL, authority=SYSTEM)
    finally:
        await fs.close()
    assert encodings == [None]
    assert {seen.headers.get("accept-encoding") for seen in server.seen} == {"identity"}
    assert (called.exit_code, called.errors[0].kind) == (2, ErrorKind.invalid)


@pytest.mark.parametrize("encoding", list(_ENCODERS))
@pytest.mark.parametrize(("status", "media_type"), SHAPES)
async def test_a_compressed_refusal_is_answered_as_the_plain_one(
    status: int, media_type: str, encoding: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a refusal read as "the tool may have run", or as the end of the session, for being compressed."""
    server = RecordingServer()
    server.override["tools/call"] = lambda request, body: _reply(
        request, status, media_type, encoding, _ENCODERS[encoding](_refusal(body["id"], media_type))
    )
    fs = await _connected(monkeypatch, server)
    try:
        called = await fs.exec(CALL, authority=SYSTEM)
        assert (called.exit_code, called.errors[0].kind) == (2, ErrorKind.invalid)
        assert "bad argument x" in called.errors[0].message
        assert await _settled(fs) == [True]
        assert fs._mcp.servers["maps"].is_connected
    finally:
        await fs.close()


async def test_a_resumed_stream_is_decoded_too(monkeypatch: pytest.MonkeyPatch) -> None:
    """The call's stream ends after an event with an id, and the answer comes compressed on the GET that resumes it."""
    server = RecordingServer()
    asked: list[Any] = []

    def _cut(request: httpx2.Request, body: Any) -> httpx2.Response:
        asked.append(body["id"])
        return _reply(request, 200, SSE, None, b"id: 7\nretry: 0\n\n")

    def _resume(request: httpx2.Request, _body: Any) -> httpx2.Response | None:
        if request.headers.get("last-event-id") is None:
            return None
        return _reply(request, 200, SSE, "gzip", gzip.compress(_refusal(asked[0], SSE)))

    server.override |= {"tools/call": _cut, "GET": _resume}
    fs = await _connected(monkeypatch, server)
    try:
        called = await fs.exec(CALL, authority=SYSTEM)
        assert (called.exit_code, called.errors[0].kind) == (2, ErrorKind.invalid)
        assert await _settled(fs) == [True]
        assert fs._mcp.servers["maps"].is_connected
    finally:
        await fs.close()


# ---------------------------------------------------------------------------
# A reply the client cannot decode
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("sent", list(UNDECODABLE))
@pytest.mark.parametrize(("status", "media_type"), SHAPES)
async def test_a_reply_that_cannot_be_decoded_leaves_the_connection_whole(
    status: int, media_type: str, sent: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 4xx still says the server refused the request; a 200 leaves in doubt whether the tool ran."""
    server = RecordingServer()
    server.override["tools/call"] = lambda request, _body: _reply(request, status, media_type, *UNDECODABLE[sent])
    fs = await _connected(monkeypatch, server)
    try:
        called = await fs.exec(CALL, authority=SYSTEM)
        refused = status >= 400
        assert called.errors[0].kind == (ErrorKind.backend_unavailable if refused else ErrorKind.in_doubt)
        assert await _settled(fs) == [refused]
        assert fs._mcp.servers["maps"].is_connected
    finally:
        await fs.close()


@pytest.mark.parametrize("sent", list(UNDECODABLE))
@pytest.mark.parametrize(("status", "media_type"), SHAPES)
async def test_a_read_or_a_walk_that_cannot_be_decoded_leaves_the_connection_whole(
    status: int, media_type: str, sent: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = RecordingServer()
    fs = await _connected(monkeypatch, server)
    try:
        owner = fs._mcp.servers["maps"]
        for method in ("resources/read", "tools/list"):
            server.override[method] = lambda request, _body: _reply(request, status, media_type, *UNDECODABLE[sent])
        read = await fs.read(READ, authority=SYSTEM)
        assert read.errors[0].kind == ErrorKind.backend_unavailable
        assert owner.is_connected
        assert await owner.walk_now() is False
        assert owner.is_connected
    finally:
        await fs.close()
