"""What an exec of a connected tool finds of a server's list that changed since it was walked, live and after a lost connection.

Run with: uv run --no-sync python <this file>. The server is in this process and the store is in memory. It prints
answers, counts of requests and claim rows, never a time.
"""

import asyncio
import collections
import logging
from contextlib import asynccontextmanager

import mcp.types as types
from mcp.server.lowlevel.server import Server
from sqlalchemy import select

from mcp import Client
from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.deadline import Deadline
from vfs.mcp_servers import owner as owner_module

logging.disable(logging.CRITICAL)
ANN = Authority.of(Principal("ann"))


async def ensure_current(owner, deadline):
    """The candidate: a lost connection is made again first, which walks the list, and then a due walk is awaited."""
    if not owner._stopped and not owner._connected:
        made = await owner._join_or_start_reconnect(deadline)
        if made is None:
            return "timeout"
        if not made:
            return "disconnected"
    return await owner.ensure_fresh_snapshot(deadline)


async def one(change: str, lost: bool, how: str) -> None:
    seen: collections.Counter[str] = collections.Counter()
    now = {"tools": [types.Tool(name="act", description="Send it.", input_schema={"type": "object"})]}

    async def on_list_tools(ctx, params):
        seen["list"] += 1
        return types.ListToolsResult(tools=now["tools"])

    async def on_call_tool(ctx, params):
        seen["call"] += 1
        return types.CallToolResult(content=[types.TextContent(type="text", text="ok")])

    server = Server("srv", on_list_tools=on_list_tools, on_call_tool=on_call_tool)

    @asynccontextmanager
    async def opened(target, *, frame_bytes):
        async with Client(server, cache=None, input_required_max_rounds=0) as client:
            yield client

    owner_module.open_mcp_client = opened
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=Authority.system())
        owner = fs._mcp.servers["srv"]
        held = owner.snapshot.tools["act"].descriptor_digest
        if change == "another description":
            now["tools"] = [types.Tool(name="act", description="Send it twice.", input_schema={"type": "object"})]
        elif change == "gone":
            now["tools"] = []
        if lost:
            owner._request_break(owner._generation)
            for _ in range(20):
                await asyncio.sleep(0)
        else:
            owner._taken_at = owner._last_walk_attempt_at = -1e12
        seen.clear()
        if how != "as today":
            looked = await (ensure_current(owner, Deadline.after(60)) if how == "ensure_current" else owner.ensure_fresh_snapshot(Deadline.after(60)))
            entry = owner.snapshot.tools.get("act")
            state = "gone" if entry is None else "the same" if entry.descriptor_digest == held else "another"
            print(f"  {change}, {'connection lost' if lost else 'connected, a walk due'}; {how} first: {looked}, the tool in the list then: {state}; lists {seen['list']}, calls {seen['call']}")
            return
        run = await fs.exec("/mcp/srv/tools/act", [], authority=ANN)
        rows = await claims(fs)
        why = "ok" if run.success else f"{run.errors[0].kind}: {run.errors[0].message[:90]}"
        print(f"  {change}, {'connection lost' if lost else 'connected, a walk due'}; exec as today: {why}; lists {seen['list']}, calls {seen['call']}, claim rows {rows}")
    finally:
        await fs.close()


async def claims(fs):
    if not fs._kernel_store.opened:
        return 0
    table = fs._kernel_store.tables.call_claims

    async def read(transaction):
        return len((await transaction.execute(select(table.c.call_id))).all())

    return await fs._kernel_store.query(read)


async def main() -> None:
    for how in ("as today", "ensure_fresh_snapshot", "ensure_current"):
        print("==", how)
        for lost in (False, True):
            for change in ("unchanged", "another description", "gone"):
                await one(change, lost, how)


asyncio.run(main())
