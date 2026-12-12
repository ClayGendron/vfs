"""A legacy HTTP session is used and ended only by a caller with the subjects and the actor that opened it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from tests.mcp.conftest import SYSTEM, CallbackVerifier, mcp_http_client
from vfs.mcp import HttpTransport, http_app
from vfs.results import ErrorKind, classified

if TYPE_CHECKING:
    import httpx2

    from vfs import AsyncVirtualFileSystem

REVISION = "2025-11-25"
CLAIMS: dict[str, dict[str, object]] = {
    "tok-alice": {"sub": "alice"},
    "tok-alice-again": {"sub": "alice"},
    "tok-alice-client": {"sub": "alice", "client_id": "ide-ext"},
    "tok-alice-client-again": {"sub": "alice", "client_id": "ide-ext"},
    "tok-alice-for-svc": {"sub": "alice", "act": {"sub": "svc", "kind": "service"}},
    "tok-bob": {"sub": "bob"},
}


async def _handle_token(tok: str) -> Any:
    return CLAIMS.get(tok, classified(ErrorKind.unauthenticated))


@pytest.fixture(params=["/mcp", "/mcp/verbs"])
def endpoint(request: pytest.FixtureRequest) -> str:
    """Each of the two HTTP endpoints, whose session managers are separate."""
    return request.param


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


async def _open_session(client: httpx2.AsyncClient, endpoint: str, token: str | None) -> str:
    params = {"protocolVersion": REVISION, "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}
    body = {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": params}
    opened = await client.post(endpoint, json=body, headers=_headers(token))
    assert opened.status_code == 200, opened.text
    session_id = opened.headers["mcp-session-id"]
    note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    assert (await client.post(endpoint, json=note, headers=_headers(token, session_id))).status_code in {200, 202}
    return session_id


async def _use(client: httpx2.AsyncClient, endpoint: str, token: str | None, session_id: str) -> int:
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    return (await client.post(endpoint, json=body, headers=_headers(token, session_id))).status_code


async def _end(client: httpx2.AsyncClient, endpoint: str, token: str | None, session_id: str) -> int:
    return (await client.delete(endpoint, headers=_headers(token, session_id))).status_code


async def test_another_callers_token_is_not_served_on_a_session(session_app: Any, endpoint: str) -> None:
    async with session_app.lifespan(), mcp_http_client(session_app) as client:
        session_id = await _open_session(client, endpoint, "tok-alice")
        assert await _use(client, endpoint, "tok-bob", session_id) == 404
        assert await _use(client, endpoint, "tok-alice", session_id) == 200


async def test_another_callers_token_cannot_end_a_session(session_app: Any, endpoint: str) -> None:
    async with session_app.lifespan(), mcp_http_client(session_app) as client:
        session_id = await _open_session(client, endpoint, "tok-alice")
        assert await _end(client, endpoint, "tok-bob", session_id) == 404
        assert await _use(client, endpoint, "tok-alice", session_id) == 200


async def test_an_anonymous_caller_cannot_end_a_named_callers_session(session_app: Any, endpoint: str) -> None:
    async with session_app.lifespan(), mcp_http_client(session_app) as client:
        session_id = await _open_session(client, endpoint, "tok-alice")
        assert await _end(client, endpoint, None, session_id) == 404
        assert await _use(client, endpoint, "tok-alice", session_id) == 200


async def test_a_named_caller_is_not_served_on_an_anonymous_session(session_app: Any, endpoint: str) -> None:
    async with session_app.lifespan(), mcp_http_client(session_app) as client:
        session_id = await _open_session(client, endpoint, None)
        assert await _use(client, endpoint, "tok-alice", session_id) == 404
        assert await _use(client, endpoint, None, session_id) == 200


@pytest.mark.parametrize("other", ["tok-alice-client", "tok-alice-for-svc"])
async def test_the_same_subjects_under_another_actor_are_not_served_on_the_session(
    session_app: Any, endpoint: str, other: str
) -> None:
    async with session_app.lifespan(), mcp_http_client(session_app) as client:
        session_id = await _open_session(client, endpoint, "tok-alice")
        assert await _use(client, endpoint, other, session_id) == 404
        assert await _use(client, endpoint, "tok-alice", session_id) == 200


@pytest.mark.parametrize("other", ["tok-alice-client", "tok-alice-for-svc"])
async def test_the_same_subjects_under_another_actor_cannot_end_the_session(
    session_app: Any, endpoint: str, other: str
) -> None:
    async with session_app.lifespan(), mcp_http_client(session_app) as client:
        session_id = await _open_session(client, endpoint, "tok-alice")
        assert await _end(client, endpoint, other, session_id) == 404
        assert await _use(client, endpoint, "tok-alice", session_id) == 200


@pytest.mark.parametrize(
    ("opener", "other"), [("tok-alice", "tok-alice-again"), ("tok-alice-client", "tok-alice-client-again")]
)
async def test_the_same_subjects_and_actor_through_another_token_are_served_on_the_session(
    session_app: Any, endpoint: str, opener: str, other: str
) -> None:
    async with session_app.lifespan(), mcp_http_client(session_app) as client:
        session_id = await _open_session(client, endpoint, opener)
        assert await _use(client, endpoint, other, session_id) == 200


async def test_the_same_subjects_and_actor_can_end_the_session(session_app: Any, endpoint: str) -> None:
    async with session_app.lifespan(), mcp_http_client(session_app) as client:
        session_id = await _open_session(client, endpoint, "tok-alice-client")
        assert await _end(client, endpoint, "tok-alice-client-again", session_id) == 200
        assert await _use(client, endpoint, "tok-alice-client", session_id) == 404


async def test_http_session_managers_enforce_finite_session_idle_and_body_bounds(session_app: Any) -> None:
    """Both StreamableHTTPSessionManager instances must enforce finite session, idle, and body limits."""
    managers = [route.endpoint._manager for route in session_app._app.routes]
    assert len(managers) == 2
    for manager in managers:
        assert isinstance(manager.max_sessions, int) and manager.max_sessions > 0
        assert isinstance(manager.session_idle_timeout, (int, float)) and manager.session_idle_timeout > 0
        assert isinstance(manager.max_request_body_size, int) and manager.max_request_body_size > 0
    # Lowering max_sessions to 1 causes a second unclosed session open to return HTTP 503.
    for manager in managers:
        manager.max_sessions = 1
    async with session_app.lifespan(), mcp_http_client(session_app) as client:
        await _open_session(client, "/mcp", "tok-alice")
        params = {"protocolVersion": REVISION, "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}
        overflow = await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": params},
            headers=_headers("tok-bob"),
        )
        assert overflow.status_code == 503
