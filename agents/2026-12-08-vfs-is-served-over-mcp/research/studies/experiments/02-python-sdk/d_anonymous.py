"""Experiment (d): what lets a request with no credentials through, and what that does to a rejected token.

Variant A uses only SDK parts: the bearer backend without `RequireAuthMiddleware`.
Variant B puts a host-written gate in front of the endpoint that tells "no Authorization header"
from "a header that did not verify", with `allow_anonymous` on and off.
"""

from __future__ import annotations

import asyncio
import json

import httpx2
import mcp_types as types
from mcp.server import Server, ServerRequestContext
from mcp.server.auth.middleware.auth_context import AuthContextMiddleware, get_access_token
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser, BearerAuthBackend
from mcp.server.auth.provider import AccessToken
from mcp.server.streamable_http_manager import StreamableHTTPASGIApp, StreamableHTTPSessionManager
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.authentication import AuthenticationMiddleware
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from harness import ACCEPT, free_port, legacy_call, serving

CASES = [
    ("no header", {}),
    ("Basic abc", {"authorization": "Basic abc"}),
    ("Bearer nonsense", {"authorization": "Bearer nonsense"}),
    ("Bearer alice", {"authorization": "Bearer alice"}),
]


class StaticVerifier:
    async def verify_token(self, token: str) -> AccessToken | None:
        return AccessToken(token="", client_id="c", scopes=[], subject=token) if token == "alice" else None


class Gate:
    """Host-written: 401 for a header that did not verify, always; 401 for no header unless anonymous is allowed."""

    def __init__(self, app: ASGIApp, *, allow_anonymous: bool, resource_metadata: str) -> None:
        self.app = app
        self.allow_anonymous = allow_anonymous
        self.resource_metadata = resource_metadata

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        presented = any(name == b"authorization" for name, _ in scope["headers"])
        if isinstance(scope.get("user"), AuthenticatedUser) or (self.allow_anonymous and not presented):
            await self.app(scope, receive, send)
            return
        challenge = f'Bearer resource_metadata="{self.resource_metadata}"'
        if presented:
            challenge = f'Bearer error="invalid_token", resource_metadata="{self.resource_metadata}"'
        body = json.dumps({"error": "invalid_token" if presented else "unauthorized"}).encode()
        headers = [(b"content-type", b"application/json"), (b"www-authenticate", challenge.encode())]
        await send({"type": "http.response.start", "status": 401, "headers": headers})
        await send({"type": "http.response.body", "body": body})


async def call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
    token = get_access_token()
    return types.CallToolResult(content=[types.TextContent(text=f"ran as {token.subject if token else 'ANONYMOUS'}")])


async def run_variant(label: str, wrap) -> None:
    port = free_port()
    manager = StreamableHTTPSessionManager(app=Server("probe", on_call_tool=call_tool), json_response=True, stateless=True)
    endpoint = wrap(StreamableHTTPASGIApp(manager), f"http://127.0.0.1:{port}/.well-known/oauth-protected-resource/mcp")
    app = Starlette(
        routes=[Route("/mcp", endpoint=endpoint)],
        middleware=[
            Middleware(AuthenticationMiddleware, backend=BearerAuthBackend(StaticVerifier())),
            Middleware(AuthContextMiddleware),
        ],
        lifespan=lambda app: manager.run(),
    )
    print(label)
    async with serving(app, port), httpx2.AsyncClient(base_url=f"http://127.0.0.1:{port}") as http:
        for name, extra in CASES:
            response = await http.post("/mcp", json=legacy_call("whoami"), headers={**ACCEPT, **extra})
            ran = response.json().get("result", {}).get("content", [{}])[0].get("text") if response.status_code == 200 else None
            print(f"  {name:16} -> {response.status_code} {ran or response.headers.get('www-authenticate')}")


async def main() -> None:
    await run_variant("A. SDK bearer backend, no RequireAuthMiddleware:", lambda app, url: app)
    await run_variant(
        "B. host gate, allow_anonymous=True:", lambda app, url: Gate(app, allow_anonymous=True, resource_metadata=url)
    )
    await run_variant(
        "B. host gate, allow_anonymous=False:", lambda app, url: Gate(app, allow_anonymous=False, resource_metadata=url)
    )


if __name__ == "__main__":
    asyncio.run(main())
