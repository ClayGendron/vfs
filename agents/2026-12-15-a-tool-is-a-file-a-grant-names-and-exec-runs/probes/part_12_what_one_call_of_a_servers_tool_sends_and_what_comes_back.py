"""What one `call_tool` of the MCP SDK that `dev` locks sends, and what comes back for each kind of reply.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_12_what_one_call_of_a_servers_tool_sends_and_what_comes_back.py

Written for part 12. Nothing in `src/` calls a server's tool, so the probe drives the SDK's own client against a
server it builds in the same process. It counts the `tools/call` requests the client sends and the times the
server's function ran, so that a second send would show.
"""

from __future__ import annotations

import asyncio
import base64
import collections
import importlib.metadata
import sys
from typing import Any

import mcp.types as types
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from pydantic import BaseModel

from mcp import Client
from vfs.call_ids import current_call
from vfs.models.kernel_rows import KERNEL_FORMAT_VERSION, KERNEL_TABLE_PREFIXES

RAN: collections.Counter[str] = collections.Counter()
PIXEL = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 24).decode()


class Place(BaseModel):
    lat: float
    lon: float


def a_server() -> MCPServer:
    srv = MCPServer("maps")

    @srv.tool()
    def text(query: str) -> str:
        RAN["text"] += 1
        return "found " + query

    @srv.tool()
    def place(query: str) -> Place:
        RAN["place"] += 1
        return Place(lat=1.5, lon=2.5)

    @srv.tool()
    def blocks() -> list[Any]:
        RAN["blocks"] += 1
        return [
            types.TextContent(type="text", text="a map follows"),
            types.ImageContent(type="image", data=PIXEL, mime_type="image/png"),
            types.AudioContent(type="audio", data=PIXEL, mime_type="audio/wav"),
            types.EmbeddedResource(
                type="resource",
                resource=types.TextResourceContents(uri="maps://legend", text="legend", mime_type="text/plain"),
            ),
            types.ResourceLink(type="resource_link", uri="maps://tile/3", name="tile"),
            types.TextContent(type="text", text="and a second text"),
        ]

    @srv.tool()
    def fails() -> str:
        RAN["fails"] += 1
        raise ToolError("no such place")

    @srv.tool()
    def crashes() -> str:
        RAN["crashes"] += 1
        raise RuntimeError("a secret path /srv/key")

    @srv.tool()
    async def slow() -> str:
        RAN["slow"] += 1
        await asyncio.sleep(30)
        return "late"

    @srv.tool()
    def nothing() -> None:
        RAN["nothing"] += 1

    return srv


def counted(client: Client) -> collections.Counter[str]:
    counts: collections.Counter[str] = collections.Counter()
    send = client.session.send_request

    async def counting(request: Any, *args: Any, **kwargs: Any) -> Any:
        counts[getattr(request, "method", type(request).__name__)] += 1
        return await send(request, *args, **kwargs)

    client.session.send_request = counting  # type: ignore[method-assign]
    return counts


def shape(result: types.CallToolResult) -> str:
    parts = []
    for block in result.content:
        dumped = block.model_dump(mode="json", by_alias=True, exclude_none=True)
        for key in ("data", "blob"):
            if key in dumped:
                dumped[key] = f"<{len(dumped[key])} base64 characters>"
        parts.append(dumped)
    return f"is_error {result.is_error}; structured {result.structured_content}; content {parts}"


async def one(client: Client, name: str, arguments: dict[str, Any] | None = None, **kwargs: Any) -> None:
    try:
        result = await client.call_tool(name, arguments, **kwargs)
        print(f"  {name}({arguments}): {shape(result)}")
    except MCPError as error:
        print(f"  {name}({arguments}): MCPError {error.error.code} {error.error.message!r}")
    except BaseException as error:
        print(f"  {name}({arguments}): {type(error).__name__}: {str(error)[:120]}")


async def main() -> None:
    print(f"python {sys.version.split()[0]}; mcp {importlib.metadata.version('mcp')}")
    print(f"the kernel store's format is {KERNEL_FORMAT_VERSION}, and its tables begin with {KERNEL_TABLE_PREFIXES}")
    print(f"outside a kernel call, current_call() is {current_call()}")
    async with Client(a_server()) as client:
        counts = counted(client)
        print("\nwhat each reply holds:")
        await one(client, "text", {"query": "paris"})
        await one(client, "place", {"query": "paris"})
        await one(client, "blocks")
        await one(client, "nothing")
        print("\nwhat each failure is:")
        await one(client, "fails")
        await one(client, "crashes")
        await one(client, "text", {})
        await one(client, "text", {"query": 3})
        await one(client, "text", {"query": "x", "extra": 1})
        await one(client, "absent")
        await one(client, "slow", read_timeout_seconds=0.2)
        print("\na call cancelled by its caller, then one more on the same client:")
        task = asyncio.ensure_future(client.call_tool("slow"))
        await asyncio.sleep(0.2)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            print("  the call was cancelled")
        await one(client, "text", {"query": "after"})
        print(f"\nrequests sent: {dict(counts)}")
        print(f"times each function ran: {dict(RAN)}")


asyncio.run(main())
