"""What a search with no path answers on a first and a later call, with one server connected.

Run from the root of the checkout: ``uv run python <this file>``. The server is one of the MCP
SDK in this process, with three tools. ``/bin`` is left out of each search, so every manual
answered is one the ``/mcp`` head ranked. Nothing is written between two calls.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import mcp.types as types
from mcp.server.lowlevel.server import Server

from mcp import Client
from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.mcp_servers import owner

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
FILES = {"a": "the policy of leave\n", "b": "the ledger of accounts\n", "c": "expiry of a lease\n"}
TOOLS = {"geocode": "Find a place on the map.", "picture": "Draw the map.", "fails": "Always fails."}


async def list_tools(_ctx, _params):
    schema = {"type": "object"}
    return types.ListToolsResult(
        tools=[types.Tool(name=name, description=said, input_schema=schema) for name, said in TOOLS.items()]
    )


@asynccontextmanager
async def in_process(_target, **_bounds):
    async with Client(Server("maps", on_list_tools=list_tools), cache=None, input_required_max_rounds=0) as client:
        yield client


async def main() -> None:
    owner.open_mcp_client = in_process
    fs = AsyncVirtualFileSystem()
    for name, text in FILES.items():
        await fs.write(path=f"/d/{name}.md", content=text, parents=True, authority=SYSTEM)
    await fs.add_mcp("maps", "https://maps.example/mcp")
    for query in ("policy", "zzzqqq"):
        for call in ("first", "later"):
            found = await fs.search(query, limit=5, globs_not=("/bin/**",), authority=ANN)
            print(f"search({query!r}), {call} call: {[(str(hit.path), round(hit.score, 3)) for hit in found]}")
            await asyncio.sleep(1)
    await fs.close()


asyncio.run(main())
