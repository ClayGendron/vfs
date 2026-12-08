"""Experiment (f): what happens to a running handler on a client disconnect, on `notifications/cancelled`,
and on server shutdown; and whether a shielded section finishes.

The tool `slow` sleeps one second and records how it ended; `shielded` does the same inside
`anyio.CancelScope(shield=True)`. Server and client share one process, so outcomes are read directly.
"""

from __future__ import annotations

import asyncio
import logging

import anyio
import httpx2
import mcp_types as types
import uvicorn
from mcp.server import Server, ServerRequestContext

from harness import ACCEPT, free_port, legacy_call, modern_body, modern_headers, serving

OUTCOMES: dict[str, str] = {}
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 0,
    "method": "initialize",
    "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "raw", "version": "0"}},
}


async def call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
    tag = (params.arguments or {})["tag"]
    OUTCOMES[tag] = "started"
    try:
        if params.name == "shielded":
            with anyio.CancelScope(shield=True):
                await anyio.sleep(1.0)
            OUTCOMES[tag] = "finished inside the shield"
            await anyio.sleep(0)
        else:
            await anyio.sleep(1.0)
        OUTCOMES[tag] = OUTCOMES[tag].replace("started", "finished")
    except anyio.get_cancelled_exc_class():
        OUTCOMES[tag] += ", then cancelled"
        raise
    return types.CallToolResult(content=[types.TextContent(text="done")])


def make_app(*, json_response: bool, stateless: bool):
    server = Server("probe", version="0.0.1", on_call_tool=call_tool)
    return server.streamable_http_app(json_response=json_response, stateless_http=stateless)


async def post(http: httpx2.AsyncClient, era: str, name: str, tag: str, *, timeout: float, extra: dict | None = None) -> str:
    try:
        if era == "modern":
            body = modern_body("tools/call", {"name": name, "arguments": {"tag": tag}}, 7)
            response = await http.post("/mcp", json=body, headers={**modern_headers("tools/call", name), **(extra or {})}, timeout=timeout)
        else:
            response = await http.post("/mcp", json=legacy_call(name, {"tag": tag}, 7), headers={**ACCEPT, **(extra or {})}, timeout=timeout)
    except httpx2.TimeoutException:
        return "client gave up and closed the connection"
    except httpx2.HTTPError as exc:
        return f"client saw {type(exc).__name__}"
    return f"{response.status_code} {response.text.strip()[:150]!r}"


async def disconnects() -> None:
    print("client drops the connection 0.2s into a 1s call:")
    for json_response in (True, False):
        port = free_port()
        async with serving(make_app(json_response=json_response, stateless=True), port):
            async with httpx2.AsyncClient(base_url=f"http://127.0.0.1:{port}") as http:
                for era in ("legacy", "modern"):
                    for name in ("slow", "shielded"):
                        tag = f"drop/{'json' if json_response else 'sse'}/{era}/{name}"
                        await post(http, era, name, tag, timeout=0.2)
                        await anyio.sleep(1.3)
                        print(f"  stateless, {'JSON' if json_response else 'SSE'} responses, {era:6}, {name:8}: handler {OUTCOMES[tag]}")


async def cancelled_notifications() -> None:
    print("client posts notifications/cancelled for request 7, 0.2s into a 1s call:")
    cancel = {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 7, "reason": "probe"}}
    for stateless in (False, True):
        port = free_port()
        async with serving(make_app(json_response=True, stateless=stateless), port):
            async with httpx2.AsyncClient(base_url=f"http://127.0.0.1:{port}") as http:
                session: dict[str, str] = {}
                if not stateless:
                    opened = await http.post("/mcp", json=INITIALIZE, headers=ACCEPT)
                    session = {"mcp-session-id": opened.headers["mcp-session-id"], "mcp-protocol-version": "2025-11-25"}
                    await http.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers={**ACCEPT, **session})
                for name in ("slow", "shielded"):
                    tag = f"cancel/{'stateless' if stateless else 'stateful'}/{name}"
                    call = asyncio.create_task(post(http, "legacy", name, tag, timeout=5, extra=session))
                    await anyio.sleep(0.2)
                    ack = await http.post("/mcp", json=cancel, headers={**ACCEPT, **session})
                    answer = await call
                    print(f"  handshake era, {'stateless' if stateless else 'stateful '}, {name:8}: cancel -> {ack.status_code}; call -> {answer}; handler {OUTCOMES[tag]}")
                if stateless:
                    tag = "cancel/modern/slow"
                    call = asyncio.create_task(post(http, "modern", "slow", tag, timeout=5))
                    await anyio.sleep(0.2)
                    ack = await http.post("/mcp", json=cancel, headers={**ACCEPT, "mcp-protocol-version": "2026-07-28"})
                    print(f"  2026-07-28,    stateless, slow    : cancel -> {ack.status_code}; call -> {await call}; handler {OUTCOMES[tag]}")


async def shutdown(grace: float | None) -> None:
    for era in ("legacy", "modern"):
        port = free_port()
        app = make_app(json_response=True, stateless=True)
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="critical", timeout_graceful_shutdown=grace)
        server = uvicorn.Server(config)
        serve = asyncio.create_task(server.serve())
        while not server.started:
            await anyio.sleep(0.02)
        tag = f"shutdown/{grace}/{era}"
        async with httpx2.AsyncClient(base_url=f"http://127.0.0.1:{port}") as http:
            call = asyncio.create_task(post(http, era, "slow", tag, timeout=5))
            await anyio.sleep(0.2)
            server.should_exit = True
            answer = await call
            await serve
        print(f"  should_exit 0.2s into a 1s call, timeout_graceful_shutdown={grace}, {era:6}: call -> {answer}; handler {OUTCOMES[tag]}")


async def main() -> None:
    logging.disable(logging.CRITICAL)
    await disconnects()
    await cancelled_notifications()
    print("server shutdown with a call in flight:")
    await shutdown(None)
    await shutdown(0.3)


if __name__ == "__main__":
    asyncio.run(main())
