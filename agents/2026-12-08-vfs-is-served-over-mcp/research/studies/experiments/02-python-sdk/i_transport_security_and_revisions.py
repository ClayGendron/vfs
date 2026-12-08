"""Experiment (i): the DNS-rebinding defaults of three ways to build the app, the body limit,
what `initialize` negotiates, and whether a `ServerMiddleware` can narrow the revisions served.
"""

from __future__ import annotations

import asyncio
import logging

import httpx2
import mcp_types as types
from mcp.server import Server, ServerRequestContext
from mcp.server.context import CallNext, HandlerResult
from mcp.server.streamable_http_manager import StreamableHTTPASGIApp, StreamableHTTPSessionManager
from mcp.shared.exceptions import MCPError
from mcp_types.version import HANDSHAKE_PROTOCOL_VERSIONS, MODERN_PROTOCOL_VERSIONS
from starlette.applications import Starlette
from starlette.routing import Route

from harness import ACCEPT, free_port, legacy_call, modern_body, modern_headers, serving

SERVED = frozenset({"2025-06-18", "2025-11-25", "2026-07-28"})


async def call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(text=f"revision={ctx.protocol_version}")])


def make_server() -> Server:
    return Server("probe", version="0.0.1", on_call_tool=call_tool)


async def narrow(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
    """Host-written middleware: refuse every message on a revision outside SERVED, `initialize` included."""
    requested = (ctx.params or {}).get("protocolVersion") if ctx.method == "initialize" else ctx.protocol_version
    if requested not in SERVED:
        raise MCPError(code=types.UNSUPPORTED_PROTOCOL_VERSION, message="Unsupported protocol version", data={"supported": sorted(SERVED), "requested": requested})
    return await call_next(ctx)


def bare_manager_app() -> Starlette:
    manager = StreamableHTTPSessionManager(app=make_server(), json_response=True, stateless=True)
    return Starlette(routes=[Route("/mcp", endpoint=StreamableHTTPASGIApp(manager))], lifespan=lambda app: manager.run())


async def security(label: str, app: Starlette) -> None:
    port = free_port()
    async with serving(app, port), httpx2.AsyncClient(base_url=f"http://127.0.0.1:{port}") as http:
        seen = []
        for name, extra in [
            ("Host 127.0.0.1", {}),
            ("Host localhost:9", {"host": "localhost:9"}),
            ("Host LOCALHOST:9", {"host": "LOCALHOST:9"}),
            ("Host evil.example", {"host": "evil.example"}),
            ("Origin http://evil.example", {"origin": "http://evil.example"}),
            ("Origin http://localhost:3000", {"origin": "http://localhost:3000"}),
            ("Content-Type text/plain", {"content-type": "text/plain"}),
        ]:
            response = await http.post("/mcp", json=legacy_call("x"), headers={**ACCEPT, **extra})
            seen.append(f"{name}: {response.status_code}")
        big = await http.post("/mcp", content=b"x" * (4 * 1024 * 1024 + 1), headers=ACCEPT)
        seen.append(f"body of 4 MiB + 1: {big.status_code}")
        print(f"{label}\n    " + "; ".join(seen))


async def revisions() -> None:
    print("registry:", HANDSHAKE_PROTOCOL_VERSIONS, MODERN_PROTOCOL_VERSIONS)
    for label, middleware in (("no host middleware", None), ("host middleware narrowing to " + str(sorted(SERVED)), narrow)):
        server = make_server()
        if middleware is not None:
            server.middleware.append(middleware)
        port = free_port()
        app = server.streamable_http_app(json_response=True, stateless_http=True)
        async with serving(app, port), httpx2.AsyncClient(base_url=f"http://127.0.0.1:{port}") as http:
            print(label)
            for offered in ("2024-11-05", "2025-06-18", "2026-07-28", "1999-01-01"):
                body = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": offered, "capabilities": {}, "clientInfo": {"name": "raw", "version": "0"}}}
                answer = (await http.post("/mcp", json=body, headers=ACCEPT)).json()
                got = answer["result"]["protocolVersion"] if "result" in answer else f"error {answer['error']['code']} {answer['error'].get('data')}"
                print(f"    initialize offering {offered}: {got}")
            for header in (None, "2024-11-05", "2025-06-18"):
                extra = {"mcp-protocol-version": header} if header else {}
                answer = (await http.post("/mcp", json=legacy_call("x"), headers={**ACCEPT, **extra})).json()
                got = answer["result"]["content"][0]["text"] if "result" in answer else f"error {answer['error']['code']}"
                print(f"    tools/call with MCP-Protocol-Version {header}: {got}")
            answer = await http.post("/mcp", json=modern_body("tools/call", {"name": "x", "arguments": {}}), headers=modern_headers("tools/call", "x"))
            print(f"    tools/call on 2026-07-28: {answer.status_code} {answer.json().get('result', {}).get('content', answer.json().get('error'))}")


async def main() -> None:
    logging.disable(logging.CRITICAL)
    await security("Server.streamable_http_app() with the default host:", make_server().streamable_http_app(json_response=True, stateless_http=True))
    await security('Server.streamable_http_app(host="0.0.0.0"):', make_server().streamable_http_app(host="0.0.0.0", json_response=True, stateless_http=True))
    await security("StreamableHTTPSessionManager built directly, no security_settings:", bare_manager_app())
    await revisions()


if __name__ == "__main__":
    asyncio.run(main())
