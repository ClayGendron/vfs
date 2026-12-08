"""Experiment (c): two tool lists at two paths, `/mcp` and `/mcp/verbs`, in one process under one verifier.

Shape 1 (works): two `Server` objects, two `StreamableHTTPSessionManager`s, two `Route`s in one Starlette
app, one lifespan that enters both managers, one authentication middleware, one metadata route per path.
Shape 2 (fails): two apps from `Server.streamable_http_app()` mounted under a parent app.
Shape 3 (works, not recommended): one `Server` whose handlers branch on the request path.
Then a concurrency check: 200 interleaved calls by two callers on both paths and both eras.
"""

from __future__ import annotations

import asyncio
import contextlib
import random
from collections.abc import AsyncIterator

import httpx2
import mcp_types as types
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server import Server, ServerRequestContext
from mcp.server.auth.middleware.auth_context import AuthContextMiddleware, get_access_token
from mcp.server.auth.middleware.bearer_auth import BearerAuthBackend, RequireAuthMiddleware
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.auth.routes import build_resource_metadata_url, create_protected_resource_routes
from mcp.server.streamable_http_manager import StreamableHTTPASGIApp, StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.authentication import AuthenticationMiddleware
from starlette.routing import Mount, Route

from harness import ACCEPT, free_port, legacy_call, modern_body, modern_headers, serving

SCHEMA = {"type": "object"}
TABLES = {
    "cli": [types.Tool(name="cli", description="Run one line.", input_schema=SCHEMA)],
    "verbs": [types.Tool(name=name, description=name, input_schema=SCHEMA) for name in ("read", "write", "ls")],
}
ISSUER = AnyHttpUrl("https://idp.example")


class StaticVerifier:
    async def verify_token(self, token: str) -> AccessToken | None:
        if token not in ("alice", "bob"):
            return None
        return AccessToken(token="", client_id="client-1", scopes=[], subject=token, claims={"iss": str(ISSUER)})


def make_server(table: str) -> Server:
    async def list_tools(ctx: ServerRequestContext, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
        return types.ListToolsResult(tools=TABLES[table])

    async def call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
        await asyncio.sleep(random.uniform(0, 0.02))
        token = get_access_token()
        by_request = ctx.request.user.access_token.subject if ctx.request is not None else None
        text = f"{table}:{params.name}:{token.subject if token else None}:{by_request}:{ctx.protocol_version}"
        return types.CallToolResult(content=[types.TextContent(text=text)])

    return Server(f"probe-{table}", version="0.0.1", on_list_tools=list_tools, on_call_tool=call_tool)


def build_app(base: str) -> Starlette:
    """Shape 1: the app a host assembles itself from the SDK's public parts."""
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True, allowed_hosts=["127.0.0.1:*"], allowed_origins=["http://127.0.0.1:*"]
    )
    routes: list[Route] = []
    managers: list[StreamableHTTPSessionManager] = []
    for path, table in (("/mcp", "cli"), ("/mcp/verbs", "verbs")):
        manager = StreamableHTTPSessionManager(
            app=make_server(table), json_response=True, stateless=True, security_settings=security
        )
        managers.append(manager)
        resource = AnyHttpUrl(f"{base}{path}")
        gate = RequireAuthMiddleware(StreamableHTTPASGIApp(manager), [], build_resource_metadata_url(resource))
        routes.append(Route(path, endpoint=gate))
        routes.extend(create_protected_resource_routes(resource_url=resource, authorization_servers=[ISSUER]))

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        async with contextlib.AsyncExitStack() as stack:
            for manager in managers:
                await stack.enter_async_context(manager.run())
            yield

    middleware = [
        Middleware(AuthenticationMiddleware, backend=BearerAuthBackend(StaticVerifier())),
        Middleware(AuthContextMiddleware),
    ]
    return Starlette(routes=routes, middleware=middleware, lifespan=lifespan)


async def tool_names(http: httpx2.AsyncClient, path: str, era: str, token: str = "alice") -> object:
    auth = {"authorization": f"Bearer {token}"}
    if era == "modern":
        response = await http.post(path, json=modern_body("tools/list"), headers={**modern_headers("tools/list"), **auth})
    else:
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        response = await http.post(path, json=body, headers={**ACCEPT, **auth})
    if response.status_code != 200:
        return f"HTTP {response.status_code} {response.text[:80]!r}"
    return [tool["name"] for tool in response.json()["result"]["tools"]]


async def one_call(http: httpx2.AsyncClient, path: str, era: str, token: str, number: int) -> bool:
    name = "cli" if path == "/mcp" else "read"
    auth = {"authorization": f"Bearer {token}"}
    if era == "modern":
        body = modern_body("tools/call", {"name": name, "arguments": {}}, number)
        response = await http.post(path, json=body, headers={**modern_headers("tools/call", name), **auth})
    else:
        response = await http.post(path, json=legacy_call(name, request_id=number), headers={**ACCEPT, **auth})
    table, _, by_contextvar, by_request, _ = response.json()["result"]["content"][0]["text"].split(":")
    return response.json()["id"] == number and by_contextvar == token and by_request == token and table == ("cli" if path == "/mcp" else "verbs")


async def shape_one() -> None:
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    app = build_app(base)
    print("shape 1 routes:", [route.path for route in app.routes])
    async with serving(app, port), httpx2.AsyncClient(base_url=base) as http:
        for path in ("/mcp", "/mcp/verbs"):
            for era in ("legacy", "modern"):
                print(f"  tools/list {path} {era}: {await tool_names(http, path, era)}")
            denied = await http.post(path, json=legacy_call("x"), headers=ACCEPT)
            print(f"  no token {path}: {denied.status_code} {denied.headers['www-authenticate']}")
            metadata = await http.get(f"/.well-known/oauth-protected-resource{path}")
            print(f"  metadata {path}: {metadata.status_code} {metadata.text}")
        slash = await http.post("/mcp/", json=legacy_call("x"), headers={**ACCEPT, "authorization": "Bearer alice"})
        print(f"  POST /mcp/ (trailing slash): {slash.status_code} location={slash.headers.get('location')}")
        other = await http.post("/mcp/other", json=legacy_call("x"), headers={**ACCEPT, "authorization": "Bearer alice"})
        print(f"  POST /mcp/other: {other.status_code}")
        jobs = [
            one_call(http, path, era, token, number)
            for number, (path, era, token) in enumerate(
                [(p, e, t) for p in ("/mcp", "/mcp/verbs") for e in ("legacy", "modern") for t in ("alice", "bob")] * 25
            )
        ]
        outcomes = await asyncio.gather(*jobs)
        print(f"  concurrency: {sum(outcomes)} of {len(outcomes)} interleaved calls saw their own caller on both readers")
        for path in ("/mcp", "/mcp/verbs"):
            async with httpx2.AsyncClient(headers={"authorization": "Bearer bob"}) as authed:
                async with Client(streamable_http_client(f"{base}{path}", http_client=authed)) as client:
                    listed = await client.list_tools()
                    print(f"  SDK Client {path}: negotiated={client.protocol_version} tools={[t.name for t in listed.tools]}")


async def shape_two() -> None:
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    cli_app = make_server("cli").streamable_http_app(streamable_http_path="/", json_response=True, stateless_http=True)
    verbs_app = make_server("verbs").streamable_http_app(streamable_http_path="/", json_response=True, stateless_http=True)
    parent = Starlette(routes=[Mount("/mcp/verbs", app=verbs_app), Mount("/mcp", app=cli_app)])
    async with serving(parent, port), httpx2.AsyncClient(base_url=base) as http:
        for path in ("/mcp", "/mcp/", "/mcp/verbs", "/mcp/verbs/"):
            try:
                print(f"  shape 2 tools/list {path}: {await tool_names(http, path, 'legacy')}")
            except Exception as exc:
                print(f"  shape 2 tools/list {path}: client saw {type(exc).__name__}")


async def shape_two_with_lifespans() -> None:
    """Shape 2b: the documented mounting recipe, the host lifespan entering each manager, auth passed to each app."""
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    servers = {"/mcp/verbs": make_server("verbs"), "/mcp": make_server("cli")}
    mounts = []
    for prefix, server in servers.items():
        auth = AuthSettings(issuer_url=ISSUER, resource_server_url=AnyHttpUrl(f"{base}{prefix}"), validate_token_resource=False)
        sub = server.streamable_http_app(
            streamable_http_path="/", json_response=True, stateless_http=True, auth=auth, token_verifier=StaticVerifier()
        )
        mounts.append(Mount(prefix, app=sub))

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        async with contextlib.AsyncExitStack() as stack:
            for server in servers.values():
                await stack.enter_async_context(server.session_manager.run())
            yield

    parent = Starlette(routes=mounts, lifespan=lifespan)
    async with serving(parent, port), httpx2.AsyncClient(base_url=base) as http:
        for path in ("/mcp", "/mcp/", "/mcp/verbs", "/mcp/verbs/"):
            print(f"  shape 2b tools/list {path}: {await tool_names(http, path, 'legacy')}")
        denied = await http.post("/mcp/verbs/", json=legacy_call("x"), headers=ACCEPT)
        print(f"  shape 2b no token /mcp/verbs/: {denied.status_code} {denied.headers.get('www-authenticate')}")
        for path in ("/.well-known/oauth-protected-resource/mcp/verbs", "/mcp/verbs/.well-known/oauth-protected-resource/mcp/verbs"):
            print(f"  shape 2b GET {path}: {(await http.get(path)).status_code}")


async def shape_three() -> None:
    port = free_port()
    base = f"http://127.0.0.1:{port}"

    async def list_tools(ctx: ServerRequestContext, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
        table = "verbs" if ctx.request is not None and ctx.request.url.path == "/mcp/verbs" else "cli"
        return types.ListToolsResult(tools=TABLES[table])

    server = Server("probe-both", on_list_tools=list_tools)
    manager = StreamableHTTPSessionManager(app=server, json_response=True, stateless=True)
    endpoint = StreamableHTTPASGIApp(manager)
    app = Starlette(
        routes=[Route("/mcp", endpoint=endpoint), Route("/mcp/verbs", endpoint=endpoint)],
        lifespan=lambda app: manager.run(),
    )
    async with serving(app, port), httpx2.AsyncClient(base_url=base) as http:
        for path in ("/mcp", "/mcp/verbs"):
            for era in ("legacy", "modern"):
                print(f"  shape 3 tools/list {path} {era}: {await tool_names(http, path, era)}")


async def main() -> None:
    await shape_one()
    await shape_two()
    await shape_two_with_lifespans()
    await shape_three()


if __name__ == "__main__":
    asyncio.run(main())
