"""Experiment (g), server half: a stdio server whose one tool sleeps a second and reports on stderr how it ended."""

from __future__ import annotations

import sys

import anyio
import mcp_types as types
from mcp.server import Server, ServerRequestContext
from mcp.server.stdio import stdio_server


async def call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
    try:
        if params.name == "shielded":
            with anyio.CancelScope(shield=True):
                await anyio.sleep(1.0)
            print("handler: finished inside the shield", file=sys.stderr, flush=True)
            await anyio.sleep(0)
        else:
            await anyio.sleep(1.0)
        print("handler: finished", file=sys.stderr, flush=True)
    except anyio.get_cancelled_exc_class():
        print("handler: cancelled", file=sys.stderr, flush=True)
        raise
    return types.CallToolResult(content=[types.TextContent(text="done")])


async def main() -> None:
    server = Server("probe", version="0.0.1", on_call_tool=call_tool)
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    anyio.run(main)
