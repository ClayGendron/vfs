"""Experiment (a), server half: a low-level `mcp.server.Server` with one tool, served over stdio.

Run by `a_stdio_client.py` as a subprocess. Writes one line to stderr when `Server.run` returns,
so the client half can show what EOF on stdin does.
"""

from __future__ import annotations

import sys

import anyio
import mcp_types as types
from mcp.server import Server, ServerRequestContext
from mcp.server.stdio import stdio_server

ECHO = types.Tool(
    name="echo",
    description="Return the text it was given.",
    input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
)


async def list_tools(ctx: ServerRequestContext, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
    return types.ListToolsResult(tools=[ECHO])


async def call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
    if params.name != "echo":
        return types.CallToolResult(content=[types.TextContent(text=f"no tool {params.name}")], is_error=True)
    text = f"{(params.arguments or {}).get('text')} [revision {ctx.protocol_version}]"
    return types.CallToolResult(content=[types.TextContent(text=text)])


async def main() -> None:
    server = Server("probe", version="0.0.1", on_list_tools=list_tools, on_call_tool=call_tool)
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())
    print("server: Server.run returned", file=sys.stderr, flush=True)


if __name__ == "__main__":
    anyio.run(main)
