"""An MCP server over Streamable HTTP, in the test's own process, that records every request it is handed.

:class:`RecordingServer` is an ``httpx2`` transport: hand it to a connection
through ``build_http_transport`` and every request the client sends reaches
it, with its method, URL and headers recorded before it is answered. It speaks
the 2025-06-18 protocol with a session, lists one tool ``act`` and one text
resource, and answers a call with the text ``ok``. ``override`` answers a
JSON-RPC method, or the GET of the standing stream, or a DELETE, in place of
the default, so a test can answer 401, redirect, or echo. :class:`StandingStream`
is such an override for the GET: it holds the stream open until released, and
answers 401 to a bearer it is told to refuse. :func:`serve_on_loopback` serves a
recording server on a socket of ``127.0.0.1``, so a connection reaches it through
the HTTP library's own transport.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import httpx2

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator, Callable

# The URI of the one resource the server lists, and the body it answers a read of it with.
RESOURCE_URI = "http://mock/doc"
RESOURCE_TEXT = "the document"


@dataclass(frozen=True, slots=True)
class SeenRequest:
    """One request the server was handed: its HTTP method, URL, headers and JSON-RPC method, if any."""

    method: str
    url: str
    headers: dict[str, str]
    rpc: str | None


@dataclass(eq=False)
class RecordingServer(httpx2.AsyncBaseTransport):
    """A Streamable HTTP MCP server that records each request; see the module docstring."""

    tool_pages: int = 1
    seen: list[SeenRequest] = field(default_factory=list)
    override: dict[str, Callable[[httpx2.Request, Any], httpx2.Response | None]] = field(default_factory=dict)

    def rpc_seen(self, rpc: str) -> list[SeenRequest]:
        """Every request that carried the JSON-RPC method *rpc*."""
        return [seen for seen in self.seen if seen.rpc == rpc]

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        body: Any = None
        rpc: str | None = None
        if request.method == "POST":
            body = json.loads((await request.aread()).decode("utf-8"))
            rpc = body.get("method")
        self.seen.append(SeenRequest(request.method, str(request.url), dict(request.headers), rpc))
        hook = self.override.get(rpc or request.method)
        if hook is not None:
            answered = hook(request, body)
            if answered is not None:
                return answered
        if request.method == "GET":
            return httpx2.Response(405, request=request)
        if request.method == "DELETE":
            return httpx2.Response(204, request=request)
        return self._answer(request, body)

    def _answer(self, request: httpx2.Request, body: Any) -> httpx2.Response:
        req_id = body.get("id")
        method = body.get("method")
        if method == "server/discover":
            return json_reply(request, error(req_id, -32601, "Method not found"))
        if method == "initialize":
            result = {
                "protocolVersion": "2025-06-18",
                "capabilities": {"tools": {}, "resources": {}},
                "serverInfo": {"name": "recording", "version": "1"},
            }
            return json_reply(request, ok(req_id, result), session="sess-1")
        if method == "tools/list":
            cursor = (body.get("params") or {}).get("cursor")
            page = 0 if cursor is None else int(cursor)
            tools = [{"name": "act" if page == 0 else f"act{page}", "inputSchema": {"type": "object"}}]
            result: dict[str, Any] = {"tools": tools}
            if page + 1 < self.tool_pages:
                result["nextCursor"] = str(page + 1)
            return json_reply(request, ok(req_id, result))
        if method == "resources/list":
            resources = [{"uri": RESOURCE_URI, "name": "doc", "mimeType": "text/plain"}]
            return json_reply(request, ok(req_id, {"resources": resources}))
        if method == "resources/templates/list":
            return json_reply(request, ok(req_id, {"resourceTemplates": []}))
        if method == "resources/read":
            contents = [{"uri": RESOURCE_URI, "mimeType": "text/plain", "text": RESOURCE_TEXT}]
            return json_reply(request, ok(req_id, {"contents": contents}))
        if method == "tools/call":
            return json_reply(request, ok(req_id, {"content": [{"type": "text", "text": "ok"}]}))
        if req_id is not None:
            return json_reply(request, error(req_id, -32601, "Method not found"))
        return httpx2.Response(202, request=request)


@dataclass(eq=False)
class StandingStream:
    """The GET of the standing stream: held open until :attr:`release` is set, then ended with a retry of 0 ms.

    A GET whose bearer is :attr:`refuse` is answered 401 and recorded in :attr:`refused`;
    every GET that was answered a stream is counted in :attr:`opened`.
    """

    refuse: str | None = None
    release: asyncio.Event = field(default_factory=asyncio.Event)
    opened: int = 0
    refused: list[str] = field(default_factory=list)

    def __call__(self, request: httpx2.Request, _body: Any) -> httpx2.Response:
        bearer = request.headers.get("authorization", "").removeprefix("Bearer ")
        if self.refuse is not None and bearer == self.refuse:
            self.refused.append(bearer)
            return httpx2.Response(401, request=request)
        self.opened += 1
        release = self.release

        async def _events() -> AsyncIterator[bytes]:
            await release.wait()
            yield b"retry: 0\n\n"

        headers = {"content-type": "text/event-stream"}
        return httpx2.Response(200, headers=headers, content=_events(), request=request)


@contextlib.asynccontextmanager
async def serve_on_loopback(server: RecordingServer) -> AsyncGenerator[str]:
    """Serve *server* over HTTP/1.1 on a socket of ``127.0.0.1``, one request a connection; yields the MCP URL."""

    async def _one(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1").split("\r\n")
            method, target, _version = head[0].split(" ", 2)
            headers = [(name, value) for name, _, value in (line.partition(": ") for line in head[1:] if line)]
            length = int({name.lower(): value for name, value in headers}.get("content-length", "0"))
            content = await reader.readexactly(length) if length else b""
            request = httpx2.Request(method, f"http://127.0.0.1{target}", headers=headers, content=content)
            response = await server.handle_async_request(request)
            payload = await response.aread()
            lines = [f"HTTP/1.1 {response.status_code} {response.reason_phrase}"]
            lines += [f"{k}: {v}" for k, v in response.headers.items() if k.lower() not in _HOP_HEADERS]
            lines += [f"content-length: {len(payload)}", "connection: close", "", ""]
            writer.write("\r\n".join(lines).encode("latin-1") + payload)
            await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()

    listening = await asyncio.start_server(_one, "127.0.0.1", 0)
    port = listening.sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        listening.close()
        await listening.wait_closed()


# Headers of one hop that the loopback server writes itself.
_HOP_HEADERS = frozenset({"content-length", "transfer-encoding", "connection"})


def ok(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    """A JSON-RPC result."""
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    """A JSON-RPC error."""
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def json_reply(request: httpx2.Request, payload: dict[str, Any], *, session: str | None = None) -> httpx2.Response:
    """A 200 JSON reply to *request*, with a session header where *session* is given."""
    headers = {"content-type": "application/json"}
    if session is not None:
        headers["mcp-session-id"] = session
    return httpx2.Response(200, headers=headers, content=json.dumps(payload).encode(), request=request)


def status(code: int, *, location: str | None = None) -> Callable[[httpx2.Request, Any], httpx2.Response]:
    """An override that answers *code*, with a ``Location`` header where *location* is given."""

    def _answer(request: httpx2.Request, _body: Any) -> httpx2.Response:
        headers = {} if location is None else {"location": location}
        return httpx2.Response(code, headers=headers, request=request)

    return _answer
