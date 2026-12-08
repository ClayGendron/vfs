"""Probe: a miniature of the HTTP front spec 1 decides, on the SDK's low-level server, mcp 2.3.0.

One gate in front of two stateless session managers: Host, Origin, method, credentials, in that
order, then the SDK. The handlers answer fixed text; no file system is behind them. It answers
the questions the spec's decisions rest on and the studies did not run.

Run from the repository root: uv run --no-sync python <this file>
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import socket
from typing import Any

import anyio
import httpx2
import mcp_types as types
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server import Server, ServerRequestContext
from mcp.server.caching import CacheHint
from mcp.server.streamable_http_manager import StreamableHTTPASGIApp, StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.exceptions import MCPError
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

MODERN = "2026-07-28"
CALLER_KEY = "vfs.mcp.caller"
TOKENS = {"ada-token": "ada", "bob-token": "bob"}
BODY_CAP = 4 * 1024 * 1024
COUNTS = {"verify": 0, "list": 0, "call": 0}
SEEN: list[dict[str, Any]] = []

TOOL = types.Tool(
    name="cli",
    description="Run one line.",
    input_schema={"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},
    annotations=types.ToolAnnotations(
        read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False
    ),
    _meta={"anthropic/alwaysLoad": True},
)


def make_server() -> Server:
    async def on_list_tools(ctx: ServerRequestContext, params: Any) -> types.ListToolsResult:
        COUNTS["list"] += 1
        return types.ListToolsResult(tools=[TOOL])

    async def on_call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
        COUNTS["call"] += 1
        if params.name != "cli":
            raise MCPError(types.INVALID_PARAMS, f"unknown tool: {params.name}")
        client = ctx.session.client_params
        info = None if client is None else f"{client.client_info.name}/{client.client_info.version}"
        SEEN.append({"caller": ctx.request.scope[CALLER_KEY], "client": info, "revision": ctx.protocol_version})
        try:
            if (params.arguments or {}).get("command") == "boom":
                raise RuntimeError("secret detail: /srv/private/key.pem")
            text = f"ran as {ctx.request.scope[CALLER_KEY]}"
            return types.CallToolResult(content=[types.TextContent(text=text)], is_error=False)
        except Exception:  # noqa: BLE001
            return types.CallToolResult(content=[types.TextContent(text="cli: the server failed")], is_error=True)

    return Server(
        "vfs",
        version="0.0.22",
        instructions="Files served by vfs. Use the cli tool.",
        cache_hints={"tools/list": CacheHint(ttl_ms=0, scope="private")},
        get_tool_input_schema=lambda name: TOOL.input_schema if name == "cli" else None,
        on_list_tools=on_list_tools,
        on_call_tool=on_call_tool,
    )


class Gate:
    """Host, Origin, method and credentials, in that order, before the SDK reads a byte of the body."""

    def __init__(self, app: Any, *, hosts: set[str], origins: set[str], allow_anonymous: bool, metadata: str | None):
        self.app, self.hosts, self.origins = app, hosts, origins
        self.allow_anonymous, self.metadata = allow_anonymous, metadata

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        headers = [(key, value.decode("latin-1")) for key, value in scope["headers"]]
        host = [value for key, value in headers if key == b"host"]
        if len(host) != 1 or host[0].lower() not in self.hosts:
            return await Response("misdirected request", 421)(scope, receive, send)
        origin = [value for key, value in headers if key == b"origin"]
        if origin and (len(origin) != 1 or origin[0].lower() not in self.origins):
            return await Response("origin not accepted", 403)(scope, receive, send)
        if scope["method"] != "POST":
            return await Response("method not allowed", 405, headers={"Allow": "POST"})(scope, receive, send)
        given = [value for key, value in headers if key == b"authorization"]
        if not given:
            if not self.allow_anonymous:
                return await self._challenge(None, scope, receive, send)
            caller = "anon"
        else:
            scheme, _, token = given[0].partition(" ")
            COUNTS["verify"] += 1
            caller = TOKENS.get(token) if len(given) == 1 and scheme.lower() == "bearer" else None
            if caller is None:
                return await self._challenge("invalid_token", scope, receive, send)
        scope[CALLER_KEY] = caller
        await self.app(scope, receive, send)

    async def _challenge(self, error: str | None, scope: Any, receive: Any, send: Any) -> None:
        parts = [] if error is None else [f'error="{error}"']
        if self.metadata is not None:
            parts.append(f'resource_metadata="{self.metadata}"')
        challenge = "Bearer " + ", ".join(parts) if parts else "Bearer"
        response = JSONResponse({"error": "vfs.unauthenticated"}, 401, headers={"WWW-Authenticate": challenge})
        await response(scope, receive, send)


def build(port: int, *, allow_anonymous: bool = False, authorization_servers: tuple[str, ...] = ()) -> Starlette:
    base = f"http://127.0.0.1:{port}"
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
    origins = {f"http://{host}" for host in hosts}
    off = TransportSecuritySettings(enable_dns_rebinding_protection=False)
    managers = [
        StreamableHTTPSessionManager(
            make_server(), stateless=True, json_response=True, security_settings=off, max_request_body_size=BODY_CAP
        )
        for _ in ("/mcp", "/mcp/verbs")
    ]
    routes = []
    for path, manager in zip(("/mcp", "/mcp/verbs"), managers, strict=True):
        metadata = f"{base}/.well-known/oauth-protected-resource{path}" if authorization_servers else None
        gate = Gate(
            StreamableHTTPASGIApp(manager), hosts=hosts, origins=origins, allow_anonymous=allow_anonymous, metadata=metadata
        )
        routes.append(Route(path, endpoint=gate, methods=None))

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette):  # noqa: ANN202
        async with contextlib.AsyncExitStack() as stack:
            for manager in managers:
                await stack.enter_async_context(manager.run())
            yield

    app = Starlette(routes=routes, lifespan=lifespan)
    app.router.redirect_slashes = False
    return app


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextlib.asynccontextmanager
async def serving(app: Any, port: int):  # noqa: ANN201
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None, access_log=False, lifespan="on")
    server = uvicorn.Server(config)
    async with anyio.create_task_group() as tg:
        tg.start_soon(server.serve)
        while not server.started:
            await anyio.sleep(0.02)
        try:
            yield
        finally:
            server.should_exit = True


def call(name: str = "cli", command: str = "ls /", request_id: int = 1) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "method": "tools/call", "params": {"name": name, "arguments": {"command": command}}}


def modern(body: dict[str, Any]) -> dict[str, Any]:
    meta = {
        "io.modelcontextprotocol/protocolVersion": MODERN,
        "io.modelcontextprotocol/clientCapabilities": {},
        "io.modelcontextprotocol/clientInfo": {"name": "raw-client", "version": "9"},
    }
    return {**body, "params": {**body.get("params", {}), "_meta": meta}}


def show(label: str, response: httpx2.Response) -> None:
    extra = {k: v for k, v in response.headers.items() if k in ("www-authenticate", "allow", "location", "mcp-session-id")}
    print(f"{label:46} -> {response.status_code} {extra or ''} {response.text[:150]!r}")


async def main() -> None:
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    good = {"authorization": "Bearer ada-token", "content-type": "application/json"}
    list_body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    async with serving(build(port), port), httpx2.AsyncClient(base_url=base) as http:
        print("-- the order of the gate, no authorization server named")
        show("no header", await http.post("/mcp", json=list_body))
        show("bad token", await http.post("/mcp", json=list_body, headers={"authorization": "Bearer nope"}))
        show("Basic scheme", await http.post("/mcp", json=list_body, headers={"authorization": "Basic abc"}))
        show("bad Host, good token", await http.post("/mcp", json=list_body, headers={**good, "host": "evil.example"}))
        show("upper-case Host, good token", await http.post("/mcp", json=list_body, headers={**good, "host": f"LOCALHOST:{port}"}))
        show("bad Origin, good token", await http.post("/mcp", json=list_body, headers={**good, "origin": "http://evil.example"}))
        show("own Origin, good token", await http.post("/mcp", json=list_body, headers={**good, "origin": f"http://localhost:{port}"}))
        show("bad Origin, no token", await http.post("/mcp", json=list_body, headers={"origin": "http://evil.example"}))
        show("GET, good token", await http.get("/mcp", headers=good))
        show("DELETE, good token", await http.delete("/mcp", headers=good))
        show("OPTIONS, no token", await http.options("/mcp"))
        show("POST /mcp/ (trailing slash)", await http.post("/mcp/", json=list_body, headers=good))
        show("POST /nope", await http.post("/nope", json=list_body, headers=good))
        big = b"x" * (BODY_CAP + 1)
        show("body one byte over the cap, no token", await http.post("/mcp", content=big, headers={"content-type": "application/json"}))
        show("body one byte over the cap, good token", await http.post("/mcp", content=big, headers=good))
        show("content-type text/plain, good token", await http.post("/mcp", content=json.dumps(list_body), headers={**good, "content-type": "text/plain"}))
        show("accept text/html only, good token", await http.post("/mcp", json=list_body, headers={**good, "accept": "text/html"}))
        print("-- a request as curl sends it: Accept */*, no version header, no initialize")
        show("tools/call", await http.post("/mcp", json=call(), headers={**good, "accept": "*/*"}))
        show("tools/call boom (handler raises inside)", await http.post("/mcp", json=call(command="boom"), headers=good))
        show("unknown tool, handshake era", await http.post("/mcp", json=call(name="nope"), headers=good))
        show("a notification", await http.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=good))
        print("-- the 2026-07-28 shape, raw")
        mh = {**good, "accept": "application/json", "mcp-protocol-version": MODERN, "mcp-method": "tools/call", "mcp-name": "cli"}
        before = dict(COUNTS)
        show("tools/call", await http.post("/mcp", json=modern(call()), headers=mh))
        print("   list handler calls caused by that one call:", COUNTS["list"] - before["list"])
        show("unknown tool", await http.post("/mcp", json=modern(call(name="nope")), headers={**mh, "mcp-name": "nope"}))
        lh = {**mh, "mcp-method": "tools/list"}
        del lh["mcp-name"]
        listed = await http.post("/mcp", json=modern(list_body), headers=lh)
        print("   tools/list, 2026-07-28:", listed.status_code, json.dumps(listed.json()["result"])[:520])
        dh = {**lh, "mcp-method": "server/discover"}
        found = await http.post("/mcp", json=modern({"jsonrpc": "2.0", "id": 1, "method": "server/discover"}), headers=dh)
        print("   server/discover:", found.status_code, json.dumps(found.json()["result"])[:420])
        legacy = await http.post("/mcp", json=list_body, headers=good)
        print("   tools/list, no version header:", legacy.status_code, json.dumps(legacy.json()["result"])[:420])
        init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "raw", "version": "1"}}}
        show("initialize, 2025-06-18", await http.post("/mcp", json=init, headers=good))
        print("-- the SDK's own client, what a handler sees, and how many proofs one call costs")
        for mode in ("legacy", "auto"):
            before = dict(COUNTS)
            SEEN.clear()
            async with httpx2.AsyncClient(headers={"authorization": "Bearer bob-token"}) as authed:
                async with Client(streamable_http_client(f"{base}/mcp", http_client=authed), mode=mode) as client:
                    await client.list_tools()
                    reply = await client.call_tool("cli", {"command": "ls /"})
                    again = await client.call_tool("cli", {"command": "ls /"})
                    spent = {name: COUNTS[name] - before[name] for name in COUNTS}
                    print(f"   mode={mode!r}: negotiated={client.protocol_version} text={reply.content[0].text!r} {again.is_error=} work={spent}")
            print("   handler saw:", SEEN)
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    app = build(port, allow_anonymous=True, authorization_servers=("https://login.example.com/",))
    async with serving(app, port), httpx2.AsyncClient(base_url=base) as http:
        print("-- anonymous admitted, an authorization server named")
        show("no header", await http.post("/mcp", json=call()))
        show("bad token", await http.post("/mcp", json=call(), headers={"authorization": "Bearer nope"}))
        show("two Authorization headers", await http.post("/mcp", json=call(), headers=[("authorization", "Bearer ada-token"), ("authorization", "Bearer bob-token")]))


asyncio.run(main())
