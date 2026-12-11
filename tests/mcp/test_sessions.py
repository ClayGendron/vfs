"""A legacy HTTP session is used and ended only by a caller with the subjects of the one that opened it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from tests.mcp.conftest import SYSTEM, CallbackVerifier, mcp_http_client
from vfs.mcp import HttpTransport, http_app
from vfs.results import ErrorKind, classified

if TYPE_CHECKING:
    import httpx2

    from vfs import AsyncVirtualFileSystem

ENDPOINT = "/mcp/verbs"
REVISION = "2025-11-25"
CLAIMS: dict[str, dict[str, object]] = {
    "tok-alice": {"sub": "alice"},
    "tok-alice-client": {"sub": "alice", "client_id": "ide-ext"},
    "tok-bob": {"sub": "bob"},
}


async def _handle_token(tok: str) -> Any:
    return CLAIMS.get(tok, classified(ErrorKind.unauthenticated))


@pytest.fixture
async def session_app(read_fs: AsyncVirtualFileSystem) -> Any:
    """The HTTP application over a router where alice and bob may each read ``/open.md``."""
    assert (await read_fs.write(path="/open.md", content="hello", authority=SYSTEM)).success
    assert (await read_fs.grant("/", "alice", "read", authority=SYSTEM)).success
    assert (await read_fs.grant("/", "bob", "read", authority=SYSTEM)).success
    transport = HttpTransport(token_verifier=CallbackVerifier(_handle_token), allow_anonymous=True)
    return await http_app(read_fs, transport)


def _headers(token: str | None, session_id: str | None = None) -> dict[str, str]:
    headers = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": REVISION}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if session_id is not None:
        headers["Mcp-Session-Id"] = session_id
    return headers


async def _open_session(client: httpx2.AsyncClient, token: str | None) -> str:
    params = {"protocolVersion": REVISION, "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}
    body = {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": params}
    opened = await client.post(ENDPOINT, json=body, headers=_headers(token))
    assert opened.status_code == 200, opened.text
    session_id = opened.headers["mcp-session-id"]
    note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    assert (await client.post(ENDPOINT, json=note, headers=_headers(token, session_id))).status_code in {200, 202}
    return session_id


async def _stat(client: httpx2.AsyncClient, token: str | None, session_id: str) -> int:
    params = {"name": "stat", "arguments": {"path": "/open.md"}}
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}
    return (await client.post(ENDPOINT, json=body, headers=_headers(token, session_id))).status_code


async def test_another_callers_token_is_not_served_on_a_session(session_app: Any) -> None:
    async with session_app.lifespan(), mcp_http_client(session_app) as client:
        session_id = await _open_session(client, "tok-alice")
        assert await _stat(client, "tok-bob", session_id) == 404
        assert await _stat(client, "tok-alice", session_id) == 200


async def test_another_callers_token_cannot_end_a_session(session_app: Any) -> None:
    async with session_app.lifespan(), mcp_http_client(session_app) as client:
        session_id = await _open_session(client, "tok-alice")
        ended = await client.delete(ENDPOINT, headers=_headers("tok-bob", session_id))
        assert ended.status_code == 404
        assert await _stat(client, "tok-alice", session_id) == 200


async def test_an_anonymous_caller_cannot_end_a_named_callers_session(session_app: Any) -> None:
    async with session_app.lifespan(), mcp_http_client(session_app) as client:
        session_id = await _open_session(client, "tok-alice")
        ended = await client.delete(ENDPOINT, headers=_headers(None, session_id))
        assert ended.status_code == 404
        assert await _stat(client, "tok-alice", session_id) == 200


async def test_a_named_caller_is_not_served_on_an_anonymous_session(session_app: Any) -> None:
    async with session_app.lifespan(), mcp_http_client(session_app) as client:
        session_id = await _open_session(client, None)
        assert await _stat(client, "tok-alice", session_id) == 404
        assert await _stat(client, None, session_id) == 200


async def test_the_same_subjects_through_another_client_are_served_on_the_session(session_app: Any) -> None:
    async with session_app.lifespan(), mcp_http_client(session_app) as client:
        session_id = await _open_session(client, "tok-alice")
        assert await _stat(client, "tok-alice-client", session_id) == 200
