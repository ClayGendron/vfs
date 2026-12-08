"""A stdio server that a signal can stop while its input stays open: the shape spec 1 decides.

Standard input is read by a daemon thread this module owns, so no stop waits on a blocked read;
the SDK still claims standard output. SIGINT and SIGTERM end the serving scope, and the code
after it runs. Argument `sdk` serves with the SDK's own reader instead, for comparison.
"""

from __future__ import annotations

import asyncio
import os
import signal
import sys
import threading
from typing import Any

import anyio
import mcp_types as types
from mcp.server import Server, ServerRequestContext
from mcp.server.stdio import stdio_server


class StdinLines:
    """Lines of standard input as an async iterator, one line held at a time.

    Argument `buffered` reads through `sys.stdin.buffer`; otherwise the descriptor is read with
    `os.read`, which holds no interpreter lock a stop would wait on.
    """

    def __init__(self, *, buffered: bool) -> None:
        self._loop = asyncio.get_running_loop()
        self._queue: asyncio.Queue[str | None] = asyncio.Queue(maxsize=1)
        pump = self._pump_buffered if buffered else self._pump_descriptor
        threading.Thread(target=pump, daemon=True, name="vfs-mcp-stdin").start()

    def _hand(self, line: str | None) -> None:
        asyncio.run_coroutine_threadsafe(self._queue.put(line), self._loop).result()

    def _pump_buffered(self) -> None:
        try:
            for raw in iter(sys.stdin.buffer.readline, b""):
                self._hand(raw.decode("utf-8", "replace"))
            self._hand(None)
        except RuntimeError:
            return

    def _pump_descriptor(self) -> None:
        held = b""
        try:
            while chunk := os.read(0, 65536):
                held += chunk
                *lines, held = held.split(b"\n")
                for raw in lines:
                    self._hand(raw.decode("utf-8", "replace"))
            self._hand(None)
        except RuntimeError:
            return

    def __aiter__(self) -> StdinLines:
        return self

    async def __anext__(self) -> str:
        line = await self._queue.get()
        if line is None:
            raise StopAsyncIteration
        return line


async def main(reader: str) -> None:
    async def on_list_tools(ctx: ServerRequestContext, params: Any) -> types.ListToolsResult:
        tool = types.Tool(name="wait", input_schema={"type": "object"})
        return types.ListToolsResult(tools=[tool])

    async def on_call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
        client = ctx.session.client_params
        info = None if client is None else f"{client.client_info.name}/{client.client_info.version}"
        print(f"handler: started, client={info}", file=sys.stderr, flush=True)
        try:
            await anyio.sleep(float((params.arguments or {}).get("seconds", 0)))
        except BaseException as exc:
            print(f"handler: ended by {type(exc).__name__}", file=sys.stderr, flush=True)
            raise
        return types.CallToolResult(content=[types.TextContent(text="done")], is_error=False)

    server = Server("probe", version="0", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    stdin = None if reader == "sdk" else StdinLines(buffered=reader == "own-buffered")
    with anyio.CancelScope() as scope:
        loop = asyncio.get_running_loop()
        previous = {
            sig: signal.signal(sig, lambda *_: loop.call_soon_threadsafe(scope.cancel))
            for sig in (signal.SIGINT, signal.SIGTERM)
        }
        try:
            async with stdio_server(stdin=stdin) as (read, write):  # ty: ignore[invalid-argument-type]
                await server.run(read, write, server.create_initialization_options())
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
    print(f"serve returned, stopped by a signal: {scope.cancelled_caught}", file=sys.stderr, flush=True)
    print("released", file=sys.stderr, flush=True)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "own-descriptor"))
